# -*- coding: utf-8 -*-
"""退款模块 R01–R08（8 条）

对应 03-接口契约与用例矩阵 §3.5

与矩阵的两处实现差异（本项目按「幂等优先」实现，特此说明）：
- R05：矩阵期望「已退款再退款 → 42001」，实现返回 200（幂等），故断言幂等；
- R08：矩阵为「取消未支付订单 → 券释放」，当前服务无取消接口，
       改为验证「未支付订单直接退款被拒绝」。
"""
import allure
import pytest

from support import parallel

pytestmark = [pytest.mark.refund, allure.feature("退款")]


def _paid_order(client, user, amount=5000):
    oid = client.create_order(user["token"], amount).json()["data"]["order_id"]
    client.pay(user["token"], oid)
    return oid


@allure.story("R01 正常退款")
@pytest.mark.smoke
def test_R01_refund_ok(client, user, sql):
    oid = _paid_order(client, user)
    r = client.refund(user["token"], oid)

    assert r.json()["code"] == 0
    assert r.json()["data"]["status"] == "REFUNDED"
    assert sql("SELECT refunded_at FROM orders WHERE id=%s", (oid,))[0][0] is not None


@allure.story("R02 已核销订单退款")
def test_R02_refund_verified(client, user, merchant):
    oid = _paid_order(client, user)
    assert client.verify(merchant["token"], oid).json()["code"] == 0

    r = client.refund(user["token"], oid)
    assert r.json()["code"] == 0
    assert r.json()["data"]["status"] == "REFUNDED"


@allure.story("R03 退款金额精度")
def test_R03_refund_amount(client, user, tpl, make_coupon):
    tid = tpl(401, stock=5, face=1000, threshold=5000)
    cid = make_coupon(user["token"], tid)
    d = client.create_order(user["token"], 5001, cid).json()["data"]
    assert d["pay_amount"] == 4001

    client.pay(user["token"], d["order_id"])
    r = client.refund(user["token"], d["order_id"])
    assert r.json()["data"]["pay_amount"] == 4001


@allure.story("R04 重复退款（顺序两次）")
def test_R04_refund_twice(client, user, db):
    oid = _paid_order(client, user)
    first = client.refund(user["token"], oid).json()
    second = client.refund(user["token"], oid).json()

    assert first["code"] == 0 and second["code"] == 0
    assert second["data"]["status"] == "REFUNDED"
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM orders WHERE id=%s", (oid,))
        assert cur.fetchone()[0] == 1


@allure.story("R05 并发退款（5 线程）")
@pytest.mark.concurrency
def test_R05_concurrent_refund(client, user, db):
    oid = _paid_order(client, user)

    codes = parallel(lambda _: client.refund(user["token"], oid).json()["code"],
                     list(range(5)), workers=5)

    assert codes.count(0) == 5, "退款应幂等，全部返回成功"
    with db.cursor() as cur:
        cur.execute("SELECT status FROM orders WHERE id=%s", (oid,))
        assert cur.fetchone()[0] == "REFUNDED"


@allure.story("R06 已退款订单再核销 / 再支付")
def test_R06_refunded_cannot_verify_or_pay(client, user, merchant):
    oid = _paid_order(client, user)
    client.refund(user["token"], oid)

    assert client.verify(merchant["token"], oid).json()["code"] == 42001
    assert client.pay(user["token"], oid).json()["code"] == 42001


@allure.story("R07 退款后券回滚")
def test_R07_coupon_rollback(client, user, tpl, make_coupon, sql):
    tid = tpl(402, stock=5)
    cid = make_coupon(user["token"], tid)
    oid = client.create_order(user["token"], 5000, cid).json()["data"]["order_id"]
    client.pay(user["token"], oid)
    client.refund(user["token"], oid)

    status, order_id, used_at = sql(
        "SELECT status, order_id, used_at FROM coupon WHERE id=%s", (cid,))[0]
    assert status == "UNUSED"
    assert order_id is None
    assert used_at is None


@allure.story("R08 未支付订单退款")
def test_R08_refund_created_order(client, user):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]
    r = client.refund(user["token"], oid)
    assert r.json()["code"] == 42001
    assert r.status_code == 409
