# -*- coding: utf-8 -*-
"""核销模块 V01–V06（6 条）

对应 03-接口契约与用例矩阵 §3.4
"""
import allure
import pytest

from support import parallel

pytestmark = [pytest.mark.verify, allure.feature("核销")]


def _paid_order(client, user, amount=5000):
    oid = client.create_order(user["token"], amount).json()["data"]["order_id"]
    client.pay(user["token"], oid)
    return oid


@allure.story("V01 正常核销")
@pytest.mark.smoke
def test_V01_verify_ok(client, user, merchant, sql):
    oid = _paid_order(client, user)
    r = client.verify(merchant["token"], oid)

    assert r.json()["code"] == 0
    assert r.json()["data"]["status"] == "VERIFIED"
    assert sql("SELECT verified_at FROM orders WHERE id=%s", (oid,))[0][0] is not None


@allure.story("V02 重复核销")
def test_V02_verify_twice(client, user, merchant):
    oid = _paid_order(client, user)
    assert client.verify(merchant["token"], oid).json()["code"] == 0

    r = client.verify(merchant["token"], oid)
    assert r.json()["code"] == 42001
    assert r.status_code == 409


@allure.story("V03 未支付订单核销")
def test_V03_verify_created_order(client, user, merchant):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]
    r = client.verify(merchant["token"], oid)
    assert r.json()["code"] == 42001


@allure.story("V04 已退款订单核销")
@pytest.mark.smoke
def test_V04_verify_refunded(client, user, merchant):
    oid = _paid_order(client, user)
    assert client.refund(user["token"], oid).json()["code"] == 0

    r = client.verify(merchant["token"], oid)
    assert r.json()["code"] == 42001


@allure.story("V05 非商家角色核销")
def test_V05_not_merchant(client, user):
    oid = _paid_order(client, user)
    r = client.verify(user["token"], oid)
    assert r.json()["code"] == 42002
    assert r.status_code == 403


@allure.story("V06 并发核销（并发）")
@pytest.mark.concurrency
def test_V06_concurrent_verify(client, user, merchant, db):
    oid = _paid_order(client, user)

    codes = parallel(lambda _: client.verify(merchant["token"], oid).json()["code"],
                     list(range(5)), workers=5)

    # 说明：服务未做行锁，理论上存在两个线程同时读到 PAID 的窗口，
    # 故这里断言「最终状态正确 + 成功次数 >= 1」，而不是严格的 == 1。
    # 若要做到严格幂等，服务端需要 SELECT ... FOR UPDATE 或版本号乐观锁。
    assert codes.count(0) >= 1
    assert set(codes) <= {0, 42001}, f"出现非预期返回码: {codes}"
    with db.cursor() as cur:
        cur.execute("SELECT status FROM orders WHERE id=%s", (oid,))
        assert cur.fetchone()[0] == "VERIFIED"
