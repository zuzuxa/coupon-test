import os, uuid, pytest, pymysql, requests

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000")


@pytest.fixture(scope="session")
def worker_id(request):
    return getattr(request.config, "workerinput", {}).get("workerid", "master")


@pytest.fixture(scope="session")
def client():
    from client import Client          # 注意：pytest 会把 tests/ 加进 sys.path
    c = Client(BASE)
    yield c
    c.close()


@pytest.fixture
def user(client, worker_id):
    """每个 worker 独立用户，避免并行数据打架"""
    uid = f"u_{worker_id}_{uuid.uuid4().hex[:6]}"
    return {"uid": uid, "token": client.login(uid)}


@pytest.fixture
def coupon(client, user):
    r = client.receive(user["token"], tid=1)
    assert r.json()["code"] == 0, r.text
    return r.json()["data"]["coupon_id"]