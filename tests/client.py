import allure, json, requests


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.timeout = 5

    def close(self):
        self.s.close()

    def _req(self, method, path, token=None, **kw):
        headers = {"Authorization": f"Bearer tk_{token}"} if token else {}
        url = self.base + path
        r = self.s.request(method, url, headers=headers, timeout=self.timeout, **kw)
        allure.attach(f"{method} {url}\n{json.dumps(kw.get('json'), ensure_ascii=False)}",
                      "request", allure.attachment_type.TEXT)
        allure.attach(r.text, "response", allure.attachment_type.TEXT)
        return r

    # 接口层
    def login(self, uid):
        r = self.s.post(self.base + "/api/auth/login", json={"uid": uid})
        return r.json()["data"]["token"]

    def receive(self, token, tid=1):
        return self._req("POST", f"/api/coupon/templates/{tid}/receive", token)

    def stock(self, tid=1):
        return self._req("GET", f"/api/coupon/templates/{tid}/stock")

    def create_order(self, token, amount, coupon_id=None, idem=None):
        return self._req("POST", "/api/order", token,
                         json={"amount": amount, "coupon_id": coupon_id,
                               "idempotency_key": idem})

    def pay(self, token, oid):
        return self._req("POST", f"/api/order/{oid}/pay", token)

    def verify(self, token, oid):
        return self._req("POST", f"/api/order/{oid}/verify", token)

    def refund(self, token, oid):
        return self._req("POST", f"/api/order/{oid}/refund", token)

    def detail(self, token, oid):
        return self._req("GET", f"/api/order/{oid}", token)