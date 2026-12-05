import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def user(db):
    return User.objects.create_user(username="nima", email="nima@example.com", password=PASSWORD)


def login(client, username="nima", password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"username": username, "password": password}, format="json")


@pytest.mark.django_db
def test_health_ok(client):
    r = client.get("/api/v1/health/")
    assert r.status_code == 200
    assert r.json()["checks"]["database"] == "ok"


def test_custom_user_uses_uuid_pk(user):
    import uuid
    assert isinstance(user.pk, uuid.UUID)
    assert user.preferred_calendar == "jalali"


def test_login_success_returns_tokens(client, user):
    r = login(client)
    assert r.status_code == 200
    assert {"access", "refresh"} <= set(r.json())


def test_login_wrong_password_rejected(client, user):
    assert login(client, password="wrong").status_code == 401


def test_me_requires_auth(client):
    assert client.get("/api/v1/auth/me/").status_code == 401


def test_me_returns_profile_and_allows_calendar_change(client, user):
    token = login(client).json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/v1/auth/me/").json()["username"] == "nima"
    r = client.patch("/api/v1/auth/me/", {"preferred_calendar": "gregorian"}, format="json")
    assert r.status_code == 200 and r.json()["preferred_calendar"] == "gregorian"


def test_me_cannot_escalate_privileges(client, user):
    token = login(client).json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.patch("/api/v1/auth/me/", {"is_staff": True}, format="json")
    user.refresh_from_db()
    assert user.is_staff is False


def test_refresh_rotates_and_old_token_is_blacklisted(client, user):
    refresh = login(client).json()["refresh"]
    r1 = client.post("/api/v1/auth/refresh/", {"refresh": refresh}, format="json")
    assert r1.status_code == 200
    r2 = client.post("/api/v1/auth/refresh/", {"refresh": refresh}, format="json")
    assert r2.status_code == 401


def test_logout_blacklists_refresh(client, user):
    tokens = login(client).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.post("/api/v1/auth/logout/", {"refresh": tokens["refresh"]}, format="json").status_code == 204
    assert client.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401


def test_change_password_validates_policy(client, user):
    token = login(client).json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    bad = client.post("/api/v1/auth/change-password/", {"old_password": PASSWORD, "new_password": "123"}, format="json")
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
    ok = client.post("/api/v1/auth/change-password/",
                     {"old_password": PASSWORD, "new_password": "An0ther-Str0ng-One!"}, format="json")
    assert ok.status_code == 204
    assert login(APIClient(), password="An0ther-Str0ng-One!").status_code == 200


def test_error_envelope_shape_for_unauthenticated(client):
    body = client.get("/api/v1/auth/me/").json()
    assert set(body["error"]) == {"code", "message", "details"}


def test_openapi_schema_generates(client, db):
    assert client.get("/api/schema/").status_code == 200
