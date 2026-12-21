def test_health_endpoint(api_client):
    res = api_client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert "replicaSet" not in body


def test_login_invalid_credentials(api_client):
    res = api_client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert res.status_code == 401


def test_login_valid_and_me(api_client, auth_headers):
    res = api_client.get("/api/auth/me", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["username"] == "admin"


def test_protected_endpoint_without_token_rejected(api_client):
    assert api_client.get("/api/auth/me").status_code == 401
    assert api_client.get("/api/products").status_code == 401
    assert api_client.get("/api/dashboard/summary").status_code == 401
