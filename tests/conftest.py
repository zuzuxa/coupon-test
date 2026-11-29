# -*- coding: utf-8 -*-
"""公共 fixture：会话、用户、独立券模板（数据工厂）、DB/Redis 直连

设计原则：
1. 每条用例用自己的券模板（id 由用例指定），避免共享库存导致并行互相干扰；
2. xdist 并行时用户按 worker_id 隔离；
3. 模板用完即删（含券、订单、Redis key）。
"""
import os
import uuid
from datetime import datetime, timedelta

import pymysql
import pytest
import redis

from client import Client

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", 3306))
REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))


# ---------------- 基础连接 ----------------
@pytest.fixture(scope="session")
def client():
    c = Client(BASE_URL)
    yield c
    c.close()


@pytest.fixture(scope="session")
def db():
    conn = pymysql.connect(host=MYSQL_HOST, port=MYSQL_PORT, user="root",
                           password="root", database="coupon",
                           autocommit=True, charset="utf8mb4")
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def rds():
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    yield r
    r.close()


@pytest.fixture(scope="session")
def worker_id(request):
    return getattr(request.config, "workerinput", {}).get("workerid", "master")


# ---------------- 用户 ----------------
@pytest.fixture
def user(client, worker_id):
    uid = f"u_{worker_id}_{uuid.uuid4().hex[:6]}"
    return {"uid": uid, "token": client.login(uid)}


@pytest.fixture
def merchant(client):
    """商家账号：uid 以 m_ 开头即视为商家（见 app/main.py is_merchant）"""
    uid = "m_shop01"
    return {"uid": uid, "token": client.login(uid)}


# ---------------- 数据工厂 ----------------
@pytest.fixture
def tpl(db, rds):
    """创建独立券模板并设置 Redis 库存，返回 template_id；用例结束自动清理"""
    created = []

    def _make(tid: int, stock: int = 10, face: int = 1000, threshold: int = 5000,
              status: int = 1, not_started: bool = False, expired: bool = False,
              per_user: int = 1) -> int:
        now = datetime.now()
        valid_from = now + timedelta(days=1) if not_started else now - timedelta(days=1)
        valid_to = now - timedelta(days=1) if expired else now + timedelta(days=30)
        with db.cursor() as cur:
            cur.execute("DELETE FROM orders WHERE coupon_id IN "
                        "(SELECT id FROM coupon WHERE template_id=%s)", (tid,))
            cur.execute("DELETE FROM coupon WHERE template_id=%s", (tid,))
            cur.execute("DELETE FROM coupon_template WHERE id=%s", (tid,))
            cur.execute(
                "INSERT INTO coupon_template "
                "(id,name,face_value,threshold,total_stock,per_user_limit,"
                " valid_from,valid_to,status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (tid, f"测试券{tid}", face, threshold, stock, per_user,
                 valid_from, valid_to, status))
        rds.set(f"coupon:stock:{tid}", stock)
        created.append(tid)
        return tid

    yield _make

    for tid in created:
        with db.cursor() as cur:
            cur.execute("DELETE FROM orders WHERE coupon_id IN "
                        "(SELECT id FROM coupon WHERE template_id=%s)", (tid,))
            cur.execute("DELETE FROM coupon WHERE template_id=%s", (tid,))
            cur.execute("DELETE FROM coupon_template WHERE id=%s", (tid,))
        rds.delete(f"coupon:stock:{tid}")


@pytest.fixture
def make_coupon(client):
    """从指定模板领一张券，返回 coupon_id"""
    def _make(token: str, tid: int) -> int:
        r = client.receive(token, tid)
        assert r.json()["code"] == 0, f"领券失败: {r.text}"
        return r.json()["data"]["coupon_id"]
    return _make


@pytest.fixture
def sql(db):
    """直连 SQL：查状态 / 造脏状态用"""
    def _q(statement: str, args=None):
        with db.cursor() as cur:
            cur.execute(statement, args or ())
            return cur.fetchall()
    return _q
