# -*- coding: utf-8 -*-
"""下单模块 O01–O10（10 条）

对应 03-接口契约与用例矩阵 §3.2
"""
from datetime import datetime

import allure
import pytest

pytestmark = [pytest.mark.order, allure.feature("下单")]


@allure.story("O01 用券下单")
@pytest.mark.smoke
def test_O01_create_with_coupon(client, user, tpl, make_coupon, sql):
    tid = tpl(201, stock=5, face=1000, threshold=5000)
    cid = make_coupon(user["token"], tid)

    d = client.create_order(user["token"], 5000, cid).json()["data"]
    assert d["discount"] == 1000
    assert d["pay_amount"] == 4000
    assert d["status"] == "CREATED"

    rows = sql("SELECT status FROM coupon WHERE id=%s", (cid,))
    assert rows[0][0] == "LOCKED"


@allure.story("O02 已使用券再下单")
def test_O02_used_coupon(client, user, tpl, make_coupon):
    tid = tpl(202, stock=5)
    cid = make_coupon(user["token"], tid)
    oid = client.create_order(user["token"], 5000, cid).json()["data"]["order_id"]
    client.pay(user["token"], oid)

    r = client.create_order(user["token"], 5000, cid)
    assert r.json()["code"] == 41001


@allure.story("O03 门槛边界三连")
@pytest.mark.parametrize("amount, expect, tid", [
    (4999, 41003, 203),
    (5000, 0, 204),
    (5001, 0, 205),
])
def test_O03_threshold(client, user, tpl, make_coupon, amount, expect, tid):
    tmp = tpl(tid, stock=5, face=1000, threshold=5000)
    cid = make_coupon(user["token"], tmp)
    r = client.create_order(user["token"], amount, cid)
    assert r.json()["code"] == expect
    if expect == 0:
        assert r.json()["data"]["pay_amount"] == amount - 1000


@allure.story("O04 无券下单")
def test_O04_create_without_coupon(client, user):
    d = client.create_order(user["token"], 5000).json()["data"]
    assert d["discount"] == 0
    assert d["pay_amount"] == 5000


@allure.story("O05 券处于 LOCKED 时再下单")
def test_O05_locked_coupon(client, user, tpl, make_coupon):
    tid = tpl(206, stock=5)
    cid = make_coupon(user["token"], tid)

    assert client.create_order(user["token"], 5000, cid).json()["code"] == 0
    r = client.create_order(user["token"], 5000, cid)
    assert r.json()["code"] == 41001


@allure.story("O06 过期券下单")
def test_O06_expired_coupon(client, user, tpl, db):
    tid = tpl(207, stock=5, expired=True)
    with db.cursor() as cur:
        cur.execute("INSERT INTO coupon (user_id,template_id,status,received_at) "
                    "VALUES (%s,%s,'UNUSED',%s)", (user["uid"], tid, datetime.now()))
        cid = cur.lastrowid

    r = client.create_order(user["token"], 5000, cid)
    assert r.json()["code"] == 41001


@allure.story("O07 金额精度（49.99 元）")
def test_O07_amount_precision(client, user):
    d = client.create_order(user["token"], 4999).json()["data"]
    assert d["pay_amount"] == 4999
    assert isinstance(d["pay_amount"], int)
    assert d["pay_amount"] != 4998.99


@allure.story("O08 用他人券下单")
def test_O08_other_user_coupon(client, user, tpl, make_coupon):
    tid = tpl(208, stock=5)
    cid = make_coupon(user["token"], tid)

    other = client.login(f"u_other_{user['uid'][-6:]}")
    r = client.create_order(other, 5000, cid)
    assert r.json()["code"] == 41002
    assert r.status_code == 403


@allure.story("O09 下单后查他人订单")
def test_O09_query_other_order(client, user):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]

    other = client.login(f"u_other2_{user['uid'][-6:]}")
    r = client.detail(other, oid)
    assert r.json()["code"] == 42002
    assert r.status_code == 403


@allure.story("O10 幂等下单")
@pytest.mark.smoke
def test_O10_idempotent(client, user, db):
    key = f"idem-{user['uid']}"
    a = client.create_order(user["token"], 5000, idem=key).json()["data"]
    b = client.create_order(user["token"], 5000, idem=key).json()["data"]
    c = client.create_order(user["token"], 5000, idem=key).json()["data"]

    assert a["order_id"] == b["order_id"] == c["order_id"]
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM orders WHERE idempotency_key=%s", (key,))
        assert cur.fetchone()[0] == 1
