# -*- coding: utf-8 -*-
"""领券模块 C01–C12（12 条）

对应 03-接口契约与用例矩阵 §3.1
"""
import allure
import pytest

from support import parallel

pytestmark = [pytest.mark.coupon, allure.feature("领券")]


@allure.story("C01 正常领券")
@pytest.mark.smoke
def test_C01_receive_ok(client, user, tpl):
    tid = tpl(101, stock=5)
    before = client.stock(tid).json()["data"]["stock"]
    r = client.receive(user["token"], tid)
    assert r.status_code == 200
    assert r.json()["code"] == 0
    assert r.json()["data"]["stock"] == before - 1


@allure.story("C02 领走最后一张")
def test_C02_receive_last_one(client, user, tpl):
    tid = tpl(102, stock=1)
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 0
    assert client.stock(tid).json()["data"]["stock"] == 0
    # 第二个人来领 → 已抢完
    other = client.login("u_c02_other")
    assert client.receive(other, tid).json()["code"] == 40001


@allure.story("C03 库存为0再领")
def test_C03_receive_when_stock_zero(client, user, tpl):
    tid = tpl(103, stock=0)
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40001
    assert r.status_code == 409


@allure.story("C04 200线程抢100张券（并发）")
@pytest.mark.concurrency
@pytest.mark.slow
def test_C04_concurrent_no_oversell(client, user, tpl, db, rds, worker_id):
    tid = tpl(104, stock=100)
    tokens = [client.login(f"u_c04_{worker_id}_{i:03d}") for i in range(200)]

    codes = parallel(lambda t: client.receive(t, tid).json()["code"], tokens, workers=50)

    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM coupon WHERE template_id=%s", (tid,))
        rows = cur.fetchone()[0]

    assert codes.count(0) == 100, f"成功数应为 100，实际 {codes.count(0)}"
    assert rows == 100, f"DB 券记录应为 100，实际 {rows}"
    assert int(rds.get(f"coupon:stock:{tid}")) == 0


@allure.story("C05 同一用户重复领取")
@pytest.mark.smoke
def test_C05_duplicate_receive(client, user, tpl):
    tid = tpl(105, stock=5)
    assert client.receive(user["token"], tid).json()["code"] == 0
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40002
    assert r.status_code == 409


@allure.story("C06 同用户10线程并发领取（并发）")
@pytest.mark.concurrency
def test_C06_concurrent_same_user(client, user, tpl, db):
    tid = tpl(106, stock=10)
    codes = parallel(lambda _: client.receive(user["token"], tid).json()["code"],
                     list(range(10)), workers=10)

    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM coupon WHERE template_id=%s AND user_id=%s",
                    (tid, user["uid"]))
        rows = cur.fetchone()[0]

    assert codes.count(0) == 1, f"只应成功 1 次，实际 {codes.count(0)}"
    assert rows == 1


@allure.story("C07 未登录领券")
def test_C07_no_token(client, tpl):
    tid = tpl(107, stock=5)
    r = client.s.post(f"{client.base}/api/coupon/templates/{tid}/receive")
    assert r.status_code == 401


@allure.story("C08 活动未开始")
def test_C08_not_started(client, user, tpl):
    tid = tpl(108, stock=5, not_started=True)
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40003
    assert r.status_code == 403


@allure.story("C09 活动已过期")
def test_C09_expired(client, user, tpl):
    tid = tpl(109, stock=5, expired=True)
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40003


@allure.story("C10 券模板不存在")
def test_C10_template_not_exist(client, user):
    r = client.receive(user["token"], 99999)
    assert r.json()["code"] == 40004
    assert r.status_code == 404


@allure.story("C11 模板已下架")
def test_C11_template_offline(client, user, tpl):
    tid = tpl(110, stock=5, status=0)
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40005
    assert r.status_code == 403


@allure.story("C12 超出限领次数")
def test_C12_exceed_limit(client, user, tpl, db):
    tid = tpl(111, stock=5, per_user=1)
    assert client.receive(user["token"], tid).json()["code"] == 0
    r = client.receive(user["token"], tid)
    assert r.json()["code"] == 40002
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM coupon WHERE template_id=%s AND user_id=%s",
                    (tid, user["uid"]))
        assert cur.fetchone()[0] == 1
