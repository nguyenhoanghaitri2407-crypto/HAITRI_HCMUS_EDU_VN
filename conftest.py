"""Cấu hình chung cho test EduCanteen API: base URL, client có timeout, token, dữ liệu tự tạo và tự dọn."""
import itertools
import os
import time

import pytest
import requests

BASE_URL = os.environ.get("API_BASE", "http://127.0.0.1:8000")
TIMEOUT = 5


class ApiClient(requests.Session):
    """requests.Session gắn sẵn base URL và timeout mặc định."""

    def request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return super().request(method, BASE_URL + path, **kwargs)


@pytest.fixture(scope="session")
def api():
    with ApiClient() as client:
        yield client


def account(role):
    """Đọc tài khoản test từ biến môi trường, không ghi cứng mật khẩu vào code test."""
    email, password = os.environ.get(f"{role}_EMAIL"), os.environ.get(f"{role}_PASSWORD")
    if not email or not password:
        pytest.exit(f"Chưa đặt biến môi trường {role}_EMAIL / {role}_PASSWORD")
    return {"email": email, "password": password}


def bearer(api, role):
    """Đăng nhập một lần theo vai trò và trả về header Authorization Bearer."""
    r = api.post("/auth/login", json=account(role))
    assert r.status_code == 200, f"Không đăng nhập được {role}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def staff_headers(api):
    return bearer(api, "STAFF")


@pytest.fixture(scope="session")
def sv1_headers(api):
    return bearer(api, "SV1")


@pytest.fixture(scope="session")
def sv2_headers(api):
    return bearer(api, "SV2")


_dish_seq = itertools.count(1)
_run_tag = str(int(time.time() * 1000))[-5:]


def dish_payload(**changes):
    """Body hợp lệ cho POST /dishes; mỗi lần gọi trả về một tên món duy nhất."""
    idx = next(_dish_seq)
    body = {
        "name": f"Món QA-{_run_tag}-{idx:03d}",
        "category": "SNACK",
        "price": 25_000,
        "stock": 10,
    }
    body.update(changes)
    return body


@pytest.fixture
def create_dish(api, staff_headers):
    """Factory tạo món qua API, ghi lại id đã tạo và tự động DELETE sau khi test kết thúc."""
    created = []

    def _create(**changes):
        r = api.post("/dishes", json=dish_payload(**changes), headers=staff_headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _create
    for did in reversed(created):
        api.delete(f"/dishes/{did}", headers=staff_headers)


@pytest.fixture
def new_dish(create_dish):
    """Tạo sẵn một món độc lập (stock=10) cho test; tự động dọn qua create_dish."""
    r = create_dish(stock=10)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def order(api, staff_headers, create_dish):
    """Factory đặt món: ghi lại id đơn tạo thành công và tự hủy các đơn còn PENDING sau test.

    Phụ thuộc vào create_dish để đảm bảo thứ tự teardown của pytest luôn hủy đơn PENDING
    TRƯỚC khi xóa món được tạo trong cùng test (tránh 409 DISH_IN_USE khi dọn dẹp).
    """
    created = []

    def _place(headers, items):
        r = api.post("/orders", json={"items": items}, headers=headers)
        if r.status_code == 201:
            created.append(r.json()["id"])
        return r

    yield _place
    for oid in reversed(created):
        api.post(f"/orders/{oid}/cancel", headers=staff_headers)
