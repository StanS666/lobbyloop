HEADERS = {"X-Requested-With": "signage"}


def login(client) -> None:
    response = client.post("/api/login", json={"password": "test-password"}, headers=HEADERS)
    assert response.status_code == 200, response.text
