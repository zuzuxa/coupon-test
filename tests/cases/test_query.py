# -*- coding: utf-8 -*-
"""查询模块 Q01–Q02（2 条）

对应 03-接口契约与用例矩阵 §3.6
"""
import allure
import pytest

pytestmark = [pytest.mark.query, allure.feature("查询")]


@allure.story("Q01 我的券列表分页与过滤")
def test_Q01_my_coupons(client, user, tpl, make_coupon):
    tid1 = tpl(501, stock=5)
    tid2 = tpl(502, stock=5)
    make_coupon(user["token"], tid1)
    make_coupon(user["token"], tid2)

    d = client.mine(user["token"], status="UNUSED").json()["data"]
    assert d["total"] == 2
    assert all(item["status"] == "UNUSED" for item in d["list"])

    page = client.mine(user["token"], status="UNUSED", page=1, size=1).json()["data"]
    assert len(page["list"]) == 1


@allure.story("Q02 订单详情越权 + 脱敏")
def test_Q02_order_detail_auth(client, user, merchant):
    oid = client.create_order(user["token"], 5000).json()["data"]["order_id"]

    # 他人访问 → 403
    other = client.login(f"u_q02_{user['uid'][-6:]}")
    r = client.detail(other, oid)
    assert r.json()["code"] == 42002
    assert r.status_code == 403

    # 本人访问 → 手机号脱敏
    d = client.detail(user["token"], oid).json()["data"]
    assert d["phone"].startswith("187****")
