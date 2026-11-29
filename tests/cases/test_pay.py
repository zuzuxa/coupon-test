# -*- coding: utf-8 -*-
"""支付模块 P01–P08（8 条）

对应 03-接口契约与用例矩阵 §3.3
"""
from datetime import datetime

import allure
import pytest

from support import parallel

pytestmark = [pytest.mark.pay, allure.feature("支付")]


@allure.story("P01 正常支付")
@pytest.mark.smoke
def test_P01_pay_ok(client, user, tpl, make_coupon, sql):
    tid = tpl(301, stock=5)
    cid = make_coupon(user["token"], tid)
    oid = client.create_order(user["token"], 5000, cid).json()["data"]["order_id"]

    r = client.pay(user["token"], oid)
    assert r.json()["code"] == 0
    assert r.json()["data"]["status"] == "PAID"

    assert sql("SELECT status FROM coupon WHERE id=%s", (cid,))[0][0] == "USED"
    assert sql("SELECT paid_at FROM orders WHERE id=%s", (oid,))[0][0] is not None


@allure.story("P02 重复支付（幂等）")
def test_P02_pay_twice(client, user, sql):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]
    first = client.pay(user["token"], oid).json()
    second = client.pay(user["token"], oid).json()

    assert first["code"] == 0 and second["code"] == 0
    assert second["data"]["status"] == "PAID"
    assert sql("SELECT COUNT(*) FROM orders WHERE id=%s", (oid,))[0][0] == 1


@allure.story("P03 已取消订单支付")
def test_P03_pay_cancelled_order(client, user, db):
    with db.cursor() as cur:
        cur.execute("INSERT INTO orders (user_id,amount,discount,pay_amount,status,created_at) "
                    "VALUES (%s,%s,0,%s,'CANCELLED',%s)",
                    (user["uid"], 5000, 5000, datetime.now()))
        oid = cur.lastrowid

    r = client.pay(user["token"], oid)
    assert r.json()["code"] == 42001
    assert r.status_code == 409


@allure.story("P04 同一订单并发支付（并发）")
@pytest.mark.concurrency
def test_P04_concurrent_pay(client, user, db):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]

    codes = parallel(lambda _: client.pay(user["token"], oid).json()["code"],
                     list(range(10)), workers=10)

    assert codes.count(0) == 10, "重复支付应全部幂等成功"
    with db.cursor() as cur:
        cur.execute("SELECT status, paid_at FROM orders WHERE id=%s", (oid,))
        status, paid_at = cur.fetchone()
    assert status == "PAID" and paid_at is not None


@allure.story("P05 全额券支付（0 元）")
def test_P05_zero_amount(client, user, tpl, make_coupon):
    tid = tpl(302, stock=5, face=1000, threshold=1000)
    cid = make_coupon(user["token"], tid)

    d = client.create_order(user["token"], 1000, cid).json()["data"]
    assert d["pay_amount"] == 0

    r = client.pay(user["token"], d["order_id"])
    assert r.json()["code"] == 0
    assert r.json()["data"]["status"] == "PAID"


@allure.story("P06 0.01 元支付")
def test_P06_one_cent(client, user):
    d = client.create_order(user["token"], 1).json()["data"]
    assert d["pay_amount"] == 1

    r = client.pay(user["token"], d["order_id"])
    assert r.json()["code"] == 0


@allure.story("P07 支付不存在的订单")
def test_P07_pay_not_exist(client, user):
    r = client.pay(user["token"], 999999)
    assert r.json()["code"] == 42001
    assert r.status_code == 404


@allure.story("P08 未登录支付")
def test_P08_pay_without_token(client):
    r = client.s.post(f"{client.base}/api/order/1/pay")
    assert r.status_code == 401
