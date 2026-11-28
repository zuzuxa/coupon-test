def test_health(client):
    r = client.stock()
    assert r.status_code == 200
    assert r.json()["data"]["stock"] >= 0