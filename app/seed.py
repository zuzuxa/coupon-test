# -*- coding: utf-8 -*-
"""初始化数据：3 个券模板 + Redis 库存"""
from datetime import datetime, timedelta

from app.main import CouponTemplate, SessionLocal, engine, rds
from app.main import Base


def main():
    Base.metadata.create_all(engine)
    now = datetime.now()
    with SessionLocal() as db:
        db.query(CouponTemplate).delete()
        db.add_all([
            # 模板1：满 50 减 10，库存 100 —— 支撑「200 线程抢 100 张」
            CouponTemplate(id=1, name="满50减10", face_value=1000, threshold=5000,
                           total_stock=100, per_user_limit=1,
                           valid_from=now - timedelta(days=1),
                           valid_to=now + timedelta(days=30), status=1),
            # 模板2：库存 0 —— 测「已抢完」
            CouponTemplate(id=2, name="已抢完的券", face_value=2000, threshold=10000,
                           total_stock=0, per_user_limit=1,
                           valid_from=now - timedelta(days=1),
                           valid_to=now + timedelta(days=30), status=1),
            # 模板3：已过期 —— 测「过期券」
            CouponTemplate(id=3, name="过期券", face_value=500, threshold=2000,
                           total_stock=10, per_user_limit=1,
                           valid_from=now - timedelta(days=10),
                           valid_to=now - timedelta(days=1), status=1),
        ])
        db.commit()

    rds.set("coupon:stock:1", 100)
    rds.set("coupon:stock:2", 0)
    print("seed done: templates=3, stock[1]=100")


if __name__ == "__main__":
    main()
