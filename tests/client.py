# -*- coding: utf-8 -*-
"""接口层：只发请求、只返回 Response，不做断言、不拼业务"""

import json

import allure
import requests


class Client:
    def __init__(self, base: str, timeout: int = 5):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.s = requests.Session()

    def close(self):
        self.s.close()

    # ---------------- 底层 ----------------
    def _req(self, method: str, path: str, token: str = None, **kw):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        url = self.base + path
        r = self.s.request(method, url, headers=headers, timeout=self.timeout, **kw)
        try:
            body = json.dumps(kw.get("json"), ensure_ascii=False)
        except Exception:
            body = str(kw.get("json"))
        allure.attach(f"{method} {url}\n{body}", "request", allure.attachment_type.TEXT)
        allure.attach(f"HTTP {r.status_code}\n{r.text}", "response", allure.attachment_type.TEXT)
        return r

    # ---------------- 鉴权 ----------------
    def login(self, uid: str) -> str:
        r = self.s.post(self.base + "/api/auth/login", json={"uid": uid}, timeout=self.timeout)
        return r.json()["data"]["token"]

    # ---------------- 领券 ----------------
    def receive(self, token: str, tid: int = 1):
        return self._req("POST", f"/api/coupon/templates/{tid}/receive", token)

    def mine(self, token: str, status: str = "UNUSED", page: int = 1, size: int = 10):
        return self._req("GET", f"/api/coupon/mine?status={status}&page={page}&size={size}", token)

    def stock(self, tid: int = 1):
        return self._req("GET", f"/api/coupon/templates/{tid}/stock")

    # ---------------- 订单 ----------------
    def create_order(self, token: str, amount: int, coupon_id: int = None, idem: str = None):
        return self._req("POST", "/api/order", token,
                         json={"amount": amount, "coupon_id": coupon_id,
                               "idempotency_key": idem})

    def pay(self, token: str, oid: int):
        return self._req("POST", f"/api/order/{oid}/pay", token)

    def verify(self, token: str, oid: int):
        return self._req("POST", f"/api/order/{oid}/verify", token)

    def refund(self, token: str, oid: int):
        return self._req("POST", f"/api/order/{oid}/refund", token)

    def detail(self, token: str, oid: int):
        return self._req("GET", f"/api/order/{oid}", token)
