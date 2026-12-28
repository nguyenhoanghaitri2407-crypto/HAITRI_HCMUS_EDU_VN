"""API test REQ-08 đến REQ-12: đặt món, tồn kho, quyền sở hữu đơn, hủy đơn, trạng thái và hợp đồng chung."""
from datetime import datetime

import pytest
from jsonschema import validate

from schemas import ERROR, ORDER


def dish_stock(api, dish_id):
    return api.get(f"/dishes/{dish_id}").json()["stock"]


class TestReq08CreateOrder:
    def test_positive_create_multi_item_order_computes_totals(self, api, sv1_headers, order):
        # Arrange: món 1 (35.000đ) x 2 = 70.000đ; món 6 (15.000đ) x 1 = 15.000đ => tổng 85.000đ
        items = [{"dish_id": 1, "quantity": 2}, {"dish_id": 6, "quantity": 1}]
        # Act
        r = order(sv1_headers, items)
        # Assert
        assert r.status_code == 201
        assert r.headers["Content-Type"].startswith("application/json")
        body = r.json()
        validate(body, ORDER)
        assert r.headers["Location"] == f"/orders/{body['id']}"
        assert (body["student_id"], body["status"]) == (1, "PENDING")
        assert [(x["unit_price"], x["line_total"]) for x in body["items"]] == [(35_000, 70_000), (15_000, 15_000)]
        assert body["total"] == 85_000
        assert datetime.fromisoformat(body["created_at"]).tzinfo is not None

    def test_edge_quantity_min_1_and_max_10_accepted(self, sv1_headers, create_dish, order):
        dish = create_dish(price=12_000, stock=15).json()
        r_min = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 1}])
        r_max = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 10}])
        assert r_min.status_code == 201 and r_max.status_code == 201
        validate(r_min.json(), ORDER)
        validate(r_max.json(), ORDER)
        assert r_min.json()["total"] == 12_000
        assert r_max.json()["total"] == 120_000

    def test_edge_max_5_distinct_items_accepted(self, sv1_headers, order):
        # 5 dòng món khác nhau: 35k + 30k + 40k + 35k + 15k = 155.000đ
        items = [{"dish_id": did, "quantity": 1} for did in (1, 2, 3, 4, 6)]
        r = order(sv1_headers, items)
        assert r.status_code == 201
        body = r.json()
        validate(body, ORDER)
        assert len(body["items"]) == 5
        assert body["total"] == 155_000

    @pytest.mark.parametrize(
        "payload",
        [
            {"items": []},
            {},
            {"items": [{"dish_id": did, "quantity": 1} for did in (1, 2, 3, 4, 5, 6)]},
            {"items": [{"dish_id": 1, "quantity": 0}]},
            {"items": [{"dish_id": 1, "quantity": 11}]},
            {"items": [{"dish_id": 1, "quantity": 1}, {"dish_id": 1, "quantity": 2}]},
            {"items": [{"dish_id": "1", "quantity": 1}]},
        ],
    )
    def test_negative_invalid_items_return_422(self, api, sv1_headers, payload):
        r = api.post("/orders", json=payload, headers=sv1_headers)
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["field"] == "items"

    def test_negative_unknown_dish_in_order_returns_404(self, sv1_headers, order):
        r = order(sv1_headers, [{"dish_id": 9999, "quantity": 1}])
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"
        assert body["error"]["dish_id"] == 9999

    def test_negative_staff_cannot_create_order_403(self, staff_headers, order):
        r = order(staff_headers, [{"dish_id": 1, "quantity": 1}])
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"

    def test_negative_no_token_cannot_create_order_401(self, api):
        r = api.post("/orders", json={"items": [{"dish_id": 1, "quantity": 1}]})
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNAUTHORIZED"


class TestReq09Stock:
    def test_positive_order_deducts_exact_stock_on_server(self, api, sv1_headers, create_dish, order):
        d1 = create_dish(stock=10).json()
        d2 = create_dish(stock=8).json()
        r = order(sv1_headers, [{"dish_id": d1["id"], "quantity": 3}, {"dish_id": d2["id"], "quantity": 2}])
        assert r.status_code == 201
        validate(r.json(), ORDER)
        assert dish_stock(api, d1["id"]) == 7
        assert dish_stock(api, d2["id"]) == 6

    def test_edge_order_exact_remaining_stock_reaches_zero(self, api, sv1_headers, create_dish, order):
        dish = create_dish(stock=2).json()
        r = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 2}])
        assert r.status_code == 201
        after = api.get(f"/dishes/{dish['id']}").json()
        assert after["stock"] == 0
        assert after["available"] is False

    def test_negative_single_item_exceeds_stock_returns_409_and_keeps_stock(self, api, sv1_headers, create_dish, order):
        dish = create_dish(stock=2).json()
        r = order(sv1_headers, [{"dish_id": dish["id"], "quantity": 3}])
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "OUT_OF_STOCK"
        assert body["error"]["dish_id"] == dish["id"]
        assert dish_stock(api, dish["id"]) == 2

    def test_negative_multi_item_out_of_stock_rolls_back_all_dishes(self, api, sv1_headers, create_dish, order):
        # Món 1 đủ kho (10 >= 4), món 2 thiếu kho (2 < 5) => 409 OUT_OF_STOCK và KHÔNG trừ kho món nào
        d1 = create_dish(stock=10).json()
        d2 = create_dish(stock=2).json()
        r = order(sv1_headers, [{"dish_id": d1["id"], "quantity": 4}, {"dish_id": d2["id"], "quantity": 5}])
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "OUT_OF_STOCK"
        assert body["error"]["dish_id"] == d2["id"]
        assert dish_stock(api, d1["id"]) == 10   # món 1 tuyệt đối không bị trừ
        assert dish_stock(api, d2["id"]) == 2    # món 2 tuyệt đối không bị trừ

    def test_negative_second_item_not_found_does_not_deduct_first_dish(self, api, sv1_headers, create_dish, order):
        d1 = create_dish(stock=10).json()
        r = order(sv1_headers, [{"dish_id": d1["id"], "quantity": 3}, {"dish_id": 9999, "quantity": 1}])
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"
        assert body["error"]["dish_id"] == 9999
        assert dish_stock(api, d1["id"]) == 10   # món 1 không bị trừ khi món 2 trả 404


class TestReq10OrderOwnership:
    def test_positive_owner_can_view_own_order(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.get(f"/orders/{created['id']}", headers=sv1_headers)
        assert r.status_code == 200
        validate(r.json(), ORDER)
        assert r.json() == created

    def test_positive_staff_can_view_student_order(self, api, sv1_headers, staff_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.get(f"/orders/{created['id']}", headers=staff_headers)
        assert r.status_code == 200
        validate(r.json(), ORDER)
        assert r.json()["id"] == created["id"]

    def test_negative_other_student_cannot_view_order_403(self, api, sv1_headers, sv2_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.get(f"/orders/{created['id']}", headers=sv2_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"

    def test_negative_no_token_cannot_view_order_401(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.get(f"/orders/{created['id']}")
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNAUTHORIZED"

    def test_negative_unknown_order_returns_404(self, api, sv1_headers):
        r = api.get("/orders/9999", headers=sv1_headers)
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "ORDER_NOT_FOUND"


class TestReq11Cancel:
    def test_positive_owner_cancels_pending_order_and_restores_stock(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 4}]).json()
        assert dish_stock(api, new_dish["id"]) == 6
        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        assert r.status_code == 200
        body = r.json()
        validate(body, ORDER)
        assert body["status"] == "CANCELLED"
        # Kiểm tra state: tồn kho hoàn lại đúng 10 và trạng thái đơn trên server là CANCELLED
        assert dish_stock(api, new_dish["id"]) == 10
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "CANCELLED"

    def test_positive_staff_can_cancel_pending_order_and_restores_stock(self, api, sv1_headers, staff_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 3}]).json()
        r = api.post(f"/orders/{created['id']}/cancel", headers=staff_headers)
        assert r.status_code == 200
        validate(r.json(), ORDER)
        assert r.json()["status"] == "CANCELLED"
        assert dish_stock(api, new_dish["id"]) == 10

    def test_negative_cancel_already_cancelled_order_returns_409(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 4}]).json()
        first = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        assert first.status_code == 200
        second = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        assert second.status_code == 409
        body = second.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_STATUS"
        # Đảm bảo không cộng kho hai lần
        assert dish_stock(api, new_dish["id"]) == 10

    def test_negative_cancel_preparing_order_returns_409(self, api, sv1_headers, staff_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 2}]).json()
        prep = api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=staff_headers)
        assert prep.status_code == 200
        r = api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_STATUS"
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PREPARING"
        assert dish_stock(api, new_dish["id"]) == 8

    def test_negative_other_student_cannot_cancel_order_403(self, api, sv1_headers, sv2_headers, new_dish, order):
        # BOLA test: SV2 thử hủy đơn của SV1 => phải 403 FORBIDDEN, đơn vẫn PENDING, kho không đổi
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 3}]).json()
        r = api.post(f"/orders/{created['id']}/cancel", headers=sv2_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"
        assert dish_stock(api, new_dish["id"]) == 7

    def test_negative_no_token_cannot_cancel_order_401(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.post(f"/orders/{created['id']}/cancel")
        assert r.status_code == 401
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "UNAUTHORIZED"


BAD_REQUESTS = [
    ("GET", "/dishes?limit=abc", None),
    ("GET", "/dishes?limit=", None),
    ("GET", "/dishes?limit=-5", None),
    ("GET", "/dishes?page=abc", None),
    ("GET", "/dishes/999999999999999999", None),
    ("POST", "/auth/login", []),
    ("POST", "/auth/login", {"email": None, "password": None}),
    ("POST", "/auth/login", {"email": "x" * 10_000, "password": "x"}),
]


class TestReq12StatusAndContract:
    def test_positive_staff_transitions_pending_to_preparing_to_done(self, api, sv1_headers, staff_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r1 = api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=staff_headers)
        assert r1.status_code == 200
        validate(r1.json(), ORDER)
        assert r1.json()["status"] == "PREPARING"

        r2 = api.patch(f"/orders/{created['id']}/status", json={"status": "DONE"}, headers=staff_headers)
        assert r2.status_code == 200
        validate(r2.json(), ORDER)
        assert r2.json()["status"] == "DONE"
        assert api.get(f"/orders/{created['id']}", headers=staff_headers).json()["status"] == "DONE"

    def test_negative_student_cannot_change_order_status_403(self, api, sv1_headers, new_dish, order):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        r = api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=sv1_headers)
        assert r.status_code == 403
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "FORBIDDEN"
        assert api.get(f"/orders/{created['id']}", headers=sv1_headers).json()["status"] == "PENDING"

    @pytest.mark.parametrize(
        "start_state, target_state",
        [
            ("PENDING", "DONE"),         # nhảy cóc PENDING -> DONE
            ("PREPARING", "PENDING"),    # quay ngược PREPARING -> PENDING
            ("CANCELLED", "PREPARING"),  # chuyển từ đơn đã hủy
        ],
    )
    def test_negative_invalid_status_transitions_return_409(
        self, api, sv1_headers, staff_headers, new_dish, order, start_state, target_state
    ):
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        if start_state == "PREPARING":
            api.patch(f"/orders/{created['id']}/status", json={"status": "PREPARING"}, headers=staff_headers)
        elif start_state == "CANCELLED":
            api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        r = api.patch(f"/orders/{created['id']}/status", json={"status": target_state}, headers=staff_headers)
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_TRANSITION"
        assert body["error"]["field"] == "status"

    def test_negative_empty_body_on_cancelled_order_status_returns_409(
        self, api, sv1_headers, staff_headers, new_dish, order
    ):
        # Khi đơn đã CANCELLED (NEXT_STATUS = None), body rỗng {} không được gây 500 KeyError
        created = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 1}]).json()
        api.post(f"/orders/{created['id']}/cancel", headers=sv1_headers)
        r = api.patch(f"/orders/{created['id']}/status", json={}, headers=staff_headers)
        assert r.status_code == 409
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_TRANSITION"
        assert "Traceback" not in r.text

    @pytest.mark.parametrize("path", ["/dishes", "/dishes/1", "/dishes/9999", "/dishes?category=RICE"])
    def test_positive_responses_are_json_content_type(self, api, path):
        r = api.get(path)
        assert r.headers["Content-Type"].startswith("application/json")
        assert isinstance(r.json(), dict)

    @pytest.mark.parametrize("path", ["/dishes", "/dishes/1", "/dishes?category=DRINK&available=true"])
    def test_edge_response_time_under_500ms(self, api, path):
        r = api.get(path)
        assert r.status_code == 200
        assert r.elapsed.total_seconds() < 0.5
        assert isinstance(r.json(), dict)

    @pytest.mark.parametrize("path", ["/dishes/9999", "/dishes/abc", "/dishes?page=0"])
    def test_negative_error_responses_safe_and_no_traceback(self, api, path):
        r = api.get(path)
        assert 400 <= r.status_code < 500
        validate(r.json(), ERROR)
        assert "Traceback" not in r.text and 'File "' not in r.text

    @pytest.mark.parametrize("method, path, body", BAD_REQUESTS)
    def test_negative_bad_request_never_returns_5xx(self, api, method, path, body):
        r = api.request(method, path, json=body)
        assert r.status_code < 500, f"{method} {path} -> {r.status_code}"
        assert 400 <= r.status_code < 500
        validate(r.json(), ERROR)
        assert "Traceback" not in r.text
