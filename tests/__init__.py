"""Every TestClient starts logged in as admin (the app needs a login everywhere); tests that check login or the
staff role call `client.cookies.clear()` or `login_as(client, 'user')`. Password hashing is made cheap for speed."""
from fastapi.testclient import TestClient

from app import auth

auth.ITER = 1000
_init = TestClient.__init__


def login_as(client, username="admin", password=None):
    password = password or {"admin": "admin@123456", "user": "user@123"}[username]
    client.cookies.clear()
    return client.post("/dang-nhap", data={"username": username, "password": password}, follow_redirects=False)


def _init_logged_in(self, *args, **kwargs):
    _init(self, *args, **kwargs)
    login_as(self)


TestClient.__init__ = _init_logged_in
