"""Aides de test pour l'authentification Phase B (aucun secret réel)."""

from __future__ import annotations

PASSWORD = "StrongPass!1234"


def register_user(
    app,
    *,
    email: str = "alice@example.com",
    name: str = "Alice Martin",
    password: str = PASSWORD,
    language: str = "fr",
    role: str = "user",
):
    if role == "user":
        client = app.test_client()
        response = client.post(
            "/api/auth/register",
            json={
                "name": name,
                "email": email,
                "password": password,
                "password_confirmation": password,
                "language": language,
            },
        )
        assert response.status_code == 201, response.get_data(as_text=True)
        payload = response.json
        client.environ_base["HTTP_X_CSRF_TOKEN"] = payload["csrf_token"]
        return client, payload["user"], payload["csrf_token"]
    service = app.extensions["auth_service"]
    user, preferences = service.register(
        name=name,
        email=email,
        password=password,
        password_confirmation=password,
        language=language,
        role=role,
    )
    session = service.create_session(user["id"])
    client = app.test_client()
    client.set_cookie(service.cookie_name, session["raw_token"])
    client.environ_base["HTTP_X_CSRF_TOKEN"] = session["csrf_token"]
    return client, user, session["csrf_token"]
