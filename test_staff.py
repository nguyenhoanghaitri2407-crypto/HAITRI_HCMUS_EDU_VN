"""API test REQ-04 đến REQ-07: đăng nhập, phân quyền STAFF, tạo/sửa/xóa món ăn."""
import pytest
from jsonschema import validate

from conftest import account, dish_payload
from schemas import DISH, ERROR, LOGIN


class TestReq04Login:
    @pytest.mark.parametrize("role, expected_role", [("STAFF", "STAFF"), ("SV1", "STUDENT")])
    def test_positive_login_returns_token_and_role(self, api, role, expected_role):
        # Arrange
        creds = account(role)
        # Act
        r = api.post("/auth/login", json=creds)
        # Assert
        assert r.status_code == 200
        assert r.headers["Content-Type"].startswith("application/json")
        body = r.json()
        validate(body, LOGIN)
        assert body["role"] == expected_role
        assert body["token_type"] == "bearer"

    @pytest.mark.parametrize("case", ["wrong_password", "unknown_email"])
    def test_negative_wrong_credentials_returns_401(self, api, case):
        if case == "wrong_password":
            payload = {**account("SV1"), "password": "sai-mat-khau"}
        else:
            payload = {"email": "khongtontai@edu.vn", "password": "sai-mat-khau"}
        r = api.post("/auth/login", json=payload)
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_CREDENTIALS"
        assert "access_token" not in body

    @pytest.mark.parametrize(
        "body, expected_field",
        [
            ({"email": "user@edu.vn"}, "password"),
            ({"password": "some-password"}, "email"),
            ({}, "email"),
            ({"email": 12345, "password": "some-password"}, "email"),
        ],
    )
    def test_negative_missing_or_wrong_type_returns_422(self, api, body, expected_field):
        r = api.post("/auth/login", json=body)
        assert r.status_code == 422
        res = r.json()
        validate(res, ERROR)
        assert res["error"]["code"] == "VALIDATION_ERROR"
        assert res["error"]["field"] == expected_field

    def test_edge_two_wrong_then_correct_still_logs_in(self, api):
        # Sai 2 lần (biên dưới khóa 3 lần), lần 3 đúng mật khẩu vẫn đăng nhập được và reset bộ đếm
        sv2 = account("SV2")
        for _ in range(2):
            bad = api.post("/auth/login", json={**sv2, "password": "sai-mat-khau"})
            assert bad.status_code == 401
        ok = api.post("/auth/login", json=sv2)
        assert ok.status_code == 200
        validate(ok.json(), LOGIN)
        assert ok.json()["role"] == "STUDENT"

    def test_edge_fourth_attempt_after_three_wrong_is_blocked_429(self, api):
        # Dùng tài khoản SV3 riêng cho test khóa để không làm ảnh hưởng SV1, SV2
        sv3 = account("SV3")
        codes = [api.post("/auth/login", json={**sv3, "password": "sai-mat-khau"}).status_code for _ in range(3)]
        assert codes == [401, 401, 401]
        r = api.post("/auth/login", json=sv3)  # lần 4 đúng mật khẩu vẫn bị chặn 429
        assert r.status_code == 429
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "TOO_MANY_ATTEMPTS"
        assert "access_token" not in body


class TestReq05StaffOnly:
    @pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
    def test_negative_no_token_returns_401(self, api, new_dish, method):
        path = "/dishes" if method == "POST" else f"/dishes/{new_dish['id']}"
        payload = dish_payload() if method == "POST" else {"price": 50_000} if method == "PATCH" else None
        r = api.request(method, path, json=payload)
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNAUTHORIZED"
        # Kiểm tra state: món vẫn nguyên vẹn trên server
        check = api.get(f"/dishes/{new_dish['id']}")
        assert check.status_code == 200
        assert check.json()["price"] == new_dish["price"]

    @pytest.mark.parametrize("bad_auth", ["Bearer token-khong-hop-le", "khong-co-bearer", "Bearer "])
    def test_negative_invalid_token_returns_401(self, api, bad_auth):
        r = api.post("/dishes", json=dish_payload(), headers={"Authorization": bad_auth})
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNAUTHORIZED"

    def test_negative_student_cannot_create_dish_403(self, api, sv1_headers):
        before_total = api.get("/dishes", params={"limit": 20}).json()["total"]
        r = api.post("/dishes", json=dish_payload(), headers=sv1_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"
        # Kiểm tra state: tổng số món không đổi
        assert api.get("/dishes", params={"limit": 20}).json()["total"] == before_total

    def test_negative_student_cannot_patch_dish_403(self, api, sv1_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 99_000}, headers=sv1_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"
        # Kiểm tra state: giá món trên server không đổi
        assert api.get(f"/dishes/{new_dish['id']}").json()["price"] == new_dish["price"]

    def test_negative_student_cannot_delete_dish_403(self, api, sv1_headers, new_dish):
        r = api.delete(f"/dishes/{new_dish['id']}", headers=sv1_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"
        # Kiểm tra state: món phải còn tồn tại trên server
        check = api.get(f"/dishes/{new_dish['id']}")
        assert check.status_code == 200
        assert check.json()["id"] == new_dish["id"]

    def test_positive_staff_can_create_dish(self, create_dish):
        r = create_dish()
        assert r.status_code == 201
        body = r.json()
        validate(body, DISH)
        assert r.headers["Location"] == f"/dishes/{body['id']}"


class TestReq06CreateDish:
    def test_positive_create_dish_returns_201_location_and_persists(self, api, create_dish):
        # Arrange & Act
        r = create_dish(category="RICE", price=25_000, stock=15)
        # Assert
        assert r.status_code == 201
        assert r.headers["Content-Type"].startswith("application/json")
        body = r.json()
        validate(body, DISH)
        assert r.headers["Location"] == f"/dishes/{body['id']}"
        assert (body["category"], body["price"], body["stock"], body["available"]) == ("RICE", 25_000, 15, True)
        # Kiểm tra state: GET theo Location thấy đúng món đã lưu
        saved = api.get(r.headers["Location"])
        assert saved.status_code == 200
        assert saved.json() == body

    @pytest.mark.parametrize(
        "changes",
        [
            {"name": "AB"},        # biên dưới độ dài tên = 2
            {"name": "M" * 60},    # biên trên độ dài tên = 60
            {"price": 1_000},      # biên dưới giá = 1.000
            {"price": 200_000},    # biên trên giá = 200.000
            {"stock": 0},          # biên dưới tồn kho = 0 (available phải là False)
            {"stock": 500},        # biên trên tồn kho = 500
        ],
    )
    def test_edge_valid_boundary_values_accepted(self, create_dish, changes):
        r = create_dish(**changes)
        assert r.status_code == 201
        body = r.json()
        validate(body, DISH)
        assert r.headers["Location"] == f"/dishes/{body['id']}"
        assert body["available"] is (body["stock"] > 0)

    @pytest.mark.parametrize(
        "changes, field",
        [
            ({"name": "A"}, "name"),
            ({"name": "   "}, "name"),
            ({"name": "X" * 61}, "name"),
            ({"category": "FASTFOOD"}, "category"),
            ({"price": 999}, "price"),
            ({"price": 201_000}, "price"),
            ({"price": 1_500}, "price"),
            ({"price": "25000"}, "price"),
            ({"stock": -1}, "stock"),
            ({"stock": 501}, "stock"),
            ({"stock": True}, "stock"),
        ],
    )
    def test_negative_invalid_fields_return_422_with_field(self, create_dish, changes, field):
        r = create_dish(**changes)
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["field"] == field

    def test_negative_missing_required_field_returns_422(self, api, staff_headers):
        payload = dish_payload()
        del payload["price"]
        r = api.post("/dishes", json=payload, headers=staff_headers)
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["field"] == "price"

    def test_negative_duplicate_name_case_insensitive_returns_409(self, create_dish):
        # Món gốc id=1 là "Cơm gà xối mỡ" -> gửi chữ thường vẫn phải bị trùng 409
        r = create_dish(name="cơm gà xối mỡ")
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DUPLICATE_NAME"
        assert body["error"]["field"] == "name"

    def test_negative_broken_json_returns_400(self, api, staff_headers):
        headers = {**staff_headers, "Content-Type": "application/json"}
        r = api.post("/dishes", data='{"name": "Món JSON hỏng"', headers=headers)
        assert r.status_code == 400
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_JSON"

    def test_negative_wrong_content_type_returns_415(self, api, staff_headers):
        headers = {**staff_headers, "Content-Type": "text/plain"}
        r = api.post("/dishes", data="name=MonMoi&price=20000", headers=headers)
        assert r.status_code == 415
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


class TestReq07UpdateDeleteDish:
    def test_positive_patch_updates_only_provided_fields(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 45_000}, headers=staff_headers)
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH)
        assert body["price"] == 45_000
        assert (body["name"], body["category"], body["stock"]) == (
            new_dish["name"], new_dish["category"], new_dish["stock"]
        )
        # Kiểm tra state: GET lại xác nhận đã cập nhật
        saved = api.get(f"/dishes/{new_dish['id']}").json()
        assert saved["price"] == 45_000

    def test_negative_patch_invalid_price_returns_422(self, api, staff_headers, new_dish):
        r = api.patch(f"/dishes/{new_dish['id']}", json={"price": 1_500}, headers=staff_headers)
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["field"] == "price"
        # Kiểm tra state: dữ liệu không đổi
        assert api.get(f"/dishes/{new_dish['id']}").json()["price"] == new_dish["price"]

    def test_negative_patch_unknown_dish_returns_404(self, api, staff_headers):
        r = api.patch("/dishes/9999", json={"price": 20_000}, headers=staff_headers)
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"

    def test_positive_delete_dish_returns_204_then_get_404(self, api, staff_headers, new_dish):
        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)
        assert r.status_code == 204
        assert r.content == b""
        # Kiểm tra state: GET lại phải trả 404 DISH_NOT_FOUND
        after = api.get(f"/dishes/{new_dish['id']}")
        assert after.status_code == 404
        assert after.json()["error"]["code"] == "DISH_NOT_FOUND"

    def test_negative_delete_unknown_dish_returns_404(self, api, staff_headers):
        r = api.delete("/dishes/9999", headers=staff_headers)
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"

    def test_negative_delete_dish_in_pending_order_returns_409(self, api, staff_headers, sv1_headers, new_dish, order):
        placed = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}])
        assert placed.status_code == 201
        r = api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers)
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_IN_USE"
        # Kiểm tra state: món vẫn tồn tại trên server
        assert api.get(f"/dishes/{new_dish['id']}").status_code == 200
