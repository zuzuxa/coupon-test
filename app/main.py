# -*- coding: utf-8 -*-
"""被测服务：优惠券—订单链路（8 个业务接口 + 1 个登录）"""
import os
from datetime import datetime
from typing import Optional

import redis
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import (DateTime, Integer, String, UniqueConstraint, create_engine,
                        func, select)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.redis_lua import RECEIVE_LUA

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://root:root@127.0.0.1:3306/coupon?charset=utf8mb4",
)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=20, max_overflow=40)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

rds = redis.Redis(
    host=os.getenv("REDIS_HOST", "127.0.0.1"),
    port=int(os.getenv("REDIS_PORT", 6379)),
    decode_responses=True,
)


class Base(DeclarativeBase):
    pass


class CouponTemplate(Base):
    __tablename__ = "coupon_template"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    face_value: Mapped[int] = mapped_column(Integer)          # 分
    threshold: Mapped[int] = mapped_column(Integer)           # 分
    total_stock: Mapped[int] = mapped_column(Integer)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1)
    valid_from: Mapped[datetime] = mapped_column(DateTime)
    valid_to: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[int] = mapped_column(Integer, default=1)


class Coupon(Base):
    __tablename__ = "coupon"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    template_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="UNUSED")
    order_id: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)
    __table_args__ = (UniqueConstraint("user_id", "template_id", name="uk_user_tpl"),)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    coupon_id: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    amount: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer, default=0)
    pay_amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="CREATED")
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)
    refunded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=None)


# 状态机：终态不可变，非法迁移一律拒绝（D01/D02/D03 的修复点）
ALLOWED = {
    "CREATED": {"PAID", "CANCELLED"},
    "PAID": {"VERIFIED", "REFUNDED"},
    "VERIFIED": {"REFUNDED"},
    "REFUNDED": set(),
    "CANCELLED": set(),
}

app = FastAPI(title="Coupon-Order Test Target", version="1.0")


# ---------------- 基础设施 ----------------
def ok(data=None):
    return {"code": 0, "msg": "ok", "data": data or {}, "trace_id": _trace()}


def err(code: int, msg: str, http: int = 400):
    return JSONResponse(status_code=http, content={
        "code": code, "msg": msg, "data": {}, "trace_id": _trace()})


def _trace() -> str:
    return datetime.now().strftime("%H%M%S%f")[:12]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_user(authorization: str = Header(default="")):
    """简化鉴权：token 形如 tk_<uid>；uid 以 m 开头视为商家"""
    if not authorization.startswith("Bearer tk_"):
        raise HTTPException(status_code=401, detail="未登录")
    return authorization.split("tk_", 1)[1]


def is_merchant(uid: str) -> bool:
    return uid.startswith("m_")


# ---------------- 鉴权 ----------------
class LoginIn(BaseModel):
    uid: str


@app.post("/api/auth/login")
def login(body: LoginIn):
    return ok({"token": f"tk_{body.uid}", "uid": body.uid})


# ---------------- 领券 ----------------
@app.post("/api/coupon/templates/{tid}/receive")
def receive(tid: int, uid: str = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(CouponTemplate, tid)
    if not t:
        return err(40004, "券模板不存在", 404)
    if t.status != 1:
        return err(40005, "模板已下架", 403)
    now = datetime.now()
    if now < t.valid_from:
        return err(40003, "活动未开始", 403)
    if now > t.valid_to:
        return err(40003, "活动已结束", 403)

    exist = db.scalar(select(Coupon).where(Coupon.user_id == uid,
                                           Coupon.template_id == tid))
    if exist:
        return err(40002, "已领取", 409)

    got = rds.eval(RECEIVE_LUA, 1, f"coupon:stock:{tid}")
    if got == 0:
        return err(40001, "已抢完", 409)
    if got == -1:
        return err(40004, "库存未初始化", 404)

    try:
        c = Coupon(user_id=uid, template_id=tid, status="UNUSED", received_at=now)
        db.add(c)
        db.commit()
        db.refresh(c)
    except IntegrityError:
        db.rollback()
        rds.incr(f"coupon:stock:{tid}")   # 唯一索引兜底，回补库存
        return err(40002, "已领取", 409)
    return ok({"coupon_id": c.id, "stock": int(rds.get(f"coupon:stock:{tid}") or 0)})


@app.get("/api/coupon/mine")
def my_coupons(status: str = "UNUSED", page: int = 1, size: int = 10,
               uid: str = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Coupon).where(Coupon.user_id == uid,
                                           Coupon.status == status)
                      .offset((page - 1) * size).limit(size)).all()
    total = db.scalar(select(func.count()).select_from(Coupon)
                      .where(Coupon.user_id == uid, Coupon.status == status))
    return ok({"total": int(total or 0),
               "list": [{"coupon_id": c.id, "status": c.status} for c in rows]})


@app.get("/api/coupon/templates/{tid}/stock")
def stock(tid: int):
    v = rds.get(f"coupon:stock:{tid}")
    return ok({"stock": int(v) if v is not None else None})


# ---------------- 下单 ----------------
class OrderIn(BaseModel):
    amount: int
    coupon_id: Optional[int] = None
    idempotency_key: Optional[str] = None


@app.post("/api/order")
def create_order(body: OrderIn, uid: str = Depends(current_user),
                 db: Session = Depends(get_db)):
    if body.idempotency_key:
        old = db.scalar(select(Order).where(Order.idempotency_key == body.idempotency_key))
        if old:
            return ok(_order_dict(old))

    discount = 0
    coupon = None
    if body.coupon_id:
        coupon = db.get(Coupon, body.coupon_id)
        if not coupon:
            return err(41001, "券不存在", 409)
        if coupon.user_id != uid:
            return err(41002, "券不属于当前用户", 403)
        now = datetime.now()
        t = db.get(CouponTemplate, coupon.template_id)
        if coupon.status != "UNUSED":
            return err(41001, "券状态不可用", 409)
        if t and now > t.valid_to:
            return err(41001, "券已过期", 409)
        if t and body.amount < t.threshold:
            return err(41003, "未达使用门槛", 400)
        discount = t.face_value if t else 0
        coupon.status = "LOCKED"

    pay_amount = max(body.amount - discount, 0)
    o = Order(user_id=uid, coupon_id=body.coupon_id, amount=body.amount,
              discount=discount, pay_amount=pay_amount, status="CREATED",
              idempotency_key=body.idempotency_key)
    db.add(o)
    db.flush()
    if coupon:
        coupon.order_id = o.id
    db.commit()
    db.refresh(o)
    return ok(_order_dict(o))


# ---------------- 支付 ----------------
@app.post("/api/order/{oid}/pay")
def pay(oid: int, uid: str = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(Order, oid)
    if not o or o.user_id != uid:
        return err(42001, "订单不存在或无权操作", 404)
    if o.status == "PAID":
        return ok(_order_dict(o))            # 幂等：重复支付返回成功
    if "PAID" not in ALLOWED.get(o.status, set()):
        return err(42001, f"订单状态 {o.status} 不允许支付", 409)
    o.status = "PAID"
    o.paid_at = datetime.now()
    if o.coupon_id:
        c = db.get(Coupon, o.coupon_id)
        if c:
            c.status = "USED"
            c.used_at = datetime.now()
    db.commit()
    return ok(_order_dict(o))


# ---------------- 核销 ----------------
@app.post("/api/order/{oid}/verify")
def verify(oid: int, uid: str = Depends(current_user), db: Session = Depends(get_db)):
    if not is_merchant(uid):
        return err(42002, "仅商家可核销", 403)
    o = db.get(Order, oid)
    if not o:
        return err(42001, "订单不存在", 404)
    if "VERIFIED" not in ALLOWED.get(o.status, set()):
        return err(42001, f"订单状态 {o.status} 不允许核销", 409)
    o.status = "VERIFIED"
    o.verified_at = datetime.now()
    db.commit()
    return ok(_order_dict(o))


# ---------------- 退款 ----------------
@app.post("/api/order/{oid}/refund")
def refund(oid: int, uid: str = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(Order, oid)
    if not o or o.user_id != uid:
        return err(42001, "订单不存在或无权操作", 404)
    if o.status == "REFUNDED":
        return ok(_order_dict(o))            # 幂等
    if "REFUNDED" not in ALLOWED.get(o.status, set()):
        return err(42001, f"订单状态 {o.status} 不允许退款", 409)
    o.status = "REFUNDED"
    o.refunded_at = datetime.now()
    if o.coupon_id:
        c = db.get(Coupon, o.coupon_id)
        if c and c.status == "USED":
            c.status = "UNUSED"              # 券回滚
            c.order_id = None
            c.used_at = None
    db.commit()
    return ok(_order_dict(o))


# ---------------- 查询 ----------------
@app.get("/api/order/{oid}")
def order_detail(oid: int, uid: str = Depends(current_user),
                 db: Session = Depends(get_db)):
    o = db.get(Order, oid)
    if not o:
        return err(42001, "订单不存在", 404)
    if o.user_id != uid and not is_merchant(uid):
        return err(42002, "无权查看该订单", 403)
    d = _order_dict(o)
    d["phone"] = "187****5092"               # 脱敏
    return ok(d)


def _order_dict(o: Order) -> dict:
    return {
        "order_id": o.id, "status": o.status, "amount": o.amount,
        "discount": o.discount, "pay_amount": o.pay_amount,
        "coupon_id": o.coupon_id,
    }


@app.on_event("startup")
def _startup():
    Base.metadata.create_all(engine)
