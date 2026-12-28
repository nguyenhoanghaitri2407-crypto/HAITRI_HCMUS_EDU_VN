"""API test REQ-01 đến REQ-03: phân trang, lọc danh mục/tình trạng và chi tiết món ăn."""
import pytest
from jsonschema import validate

from schemas import DISH, DISH_PAGE, ERROR


class TestReq01Pagination:
    def test_positive_default_page_has_5_items(self, api):
        # Arrange
        path = "/dishes"
        # Act
        r = api.get(path)
        # Assert — đủ 5 lớp: status, header, giá trị, JSON Schema, thời gian
        assert r.status_code == 200                                      # 1. status
        assert r.headers["Content-Type"].startswith("application/json")  # 2. header
        body = r.json()
        validate(body, DISH_PAGE)                                        # 4. schema
        assert (body["page"], body["limit"], len(body["items"])) == (1, 5, 5)  # 3. giá trị
        assert (body["total"], body["total_pages"]) == (10, 2)
        assert r.elapsed.total_seconds() < 0.5                           # 5. thời gian

    def test_positive_second_page_continues_first(self, api):
        # Arrange & Act
        first = api.get("/dishes", params={"page": 1, "limit": 5})
        second = api.get("/dishes", params={"page": 2, "limit": 5})
        # Assert
        assert first.status_code == 200 and second.status_code == 200
        first_ids = [d["id"] for d in first.json()["items"]]
        second_ids = [d["id"] for d in second.json()["items"]]
        assert first_ids == [1, 2, 3, 4, 5]
        assert second_ids == [6, 7, 8, 9, 10]

    @pytest.mark.parametrize(
        "page, limit, expected_count, expected_pages",
        [
            (1, 1, 1, 10),    # biên dưới limit = 1
            (1, 20, 10, 1),   # biên trên limit = 20
            (4, 3, 1, 4),     # trang cuối không đầy (10 món / 3 -> dư 1)
        ],
    )
    def test_edge_limit_and_last_page_bounds(self, api, page, limit, expected_count, expected_pages):
        r = api.get("/dishes", params={"page": page, "limit": limit})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert len(body["items"]) == expected_count
        assert body["total_pages"] == expected_pages

    def test_edge_page_beyond_total_pages_returns_empty(self, api):
        r = api.get("/dishes", params={"page": 99, "limit": 5})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert body["items"] == []
        assert (body["total"], body["total_pages"]) == (10, 2)

    @pytest.mark.parametrize(
        "params, field",
        [
            ({"page": "0"}, "page"),
            ({"page": "-1"}, "page"),
            ({"page": "abc"}, "page"),
            ({"limit": "0"}, "limit"),
            ({"limit": "21"}, "limit"),
            ({"limit": "-1"}, "limit"),
            ({"limit": "abc"}, "limit"),
            ({"limit": ""}, "limit"),
        ],
    )
    def test_negative_invalid_page_or_limit_returns_422(self, api, params, field):
        r = api.get("/dishes", params=params)
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_PARAM"
        assert body["error"]["field"] == field


class TestReq02Filter:
    @pytest.mark.parametrize(
        "category, expected_total",
        [("RICE", 2), ("NOODLE", 3), ("DRINK", 3), ("SNACK", 2)],
    )
    def test_positive_filter_by_category(self, api, category, expected_total):
        r = api.get("/dishes", params={"category": category, "limit": 20})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert body["total"] == expected_total
        assert all(d["category"] == category for d in body["items"])

    @pytest.mark.parametrize(
        "raw_category, expected_cat, expected_total",
        [("rice", "RICE", 2), ("  nOoDlE ", "NOODLE", 3)],
    )
    def test_edge_category_case_insensitive_and_trimmed(self, api, raw_category, expected_cat, expected_total):
        r = api.get("/dishes", params={"category": raw_category, "limit": 20})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert body["total"] == expected_total
        assert all(d["category"] == expected_cat for d in body["items"])

    def test_positive_available_true_excludes_out_of_stock(self, api):
        r = api.get("/dishes", params={"available": "true", "limit": 20})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert body["total"] == 9
        ids = [d["id"] for d in body["items"]]
        assert 8 not in ids  # Nước cam (id=8) có stock=0
        assert all(d["stock"] > 0 and d["available"] is True for d in body["items"])

    def test_positive_combined_category_and_available_true(self, api):
        r = api.get("/dishes", params={"category": "drink", "available": "true", "limit": 20})
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH_PAGE)
        assert body["total"] == 2
        assert [d["id"] for d in body["items"]] == [6, 7]

    @pytest.mark.parametrize("bad_category", ["DESSERT", "INVALID_CAT"])
    def test_negative_unknown_category_returns_422(self, api, bad_category):
        r = api.get("/dishes", params={"category": bad_category})
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_PARAM"
        assert body["error"]["field"] == "category"


class TestReq03DishDetail:
    def test_positive_detail_in_stock_matches_schema_and_values(self, api):
        r = api.get("/dishes/1")
        assert r.status_code == 200
        assert r.headers["Content-Type"].startswith("application/json")
        body = r.json()
        validate(body, DISH)
        assert (body["id"], body["name"], body["category"]) == (1, "Cơm gà xối mỡ", "RICE")
        assert (body["price"], body["stock"], body["available"]) == (35_000, 20, True)

    def test_edge_zero_stock_dish_has_available_false(self, api):
        # Món 8 ("Nước cam") có stock = 0 => theo REQ-03 available = (stock > 0) phải là False
        r = api.get("/dishes/8")
        assert r.status_code == 200
        body = r.json()
        validate(body, DISH)
        assert body["stock"] == 0
        assert body["available"] is False

    def test_negative_unknown_dish_returns_404(self, api):
        r = api.get("/dishes/9999")
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"

    def test_edge_id_zero_returns_404(self, api):
        r = api.get("/dishes/0")
        assert r.status_code == 404
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "DISH_NOT_FOUND"

    @pytest.mark.parametrize("raw_id", ["abc", "-1", "1.5"])
    def test_negative_non_numeric_id_returns_422(self, api, raw_id):
        r = api.get(f"/dishes/{raw_id}")
        assert r.status_code == 422
        body = r.json()
        validate(body, ERROR)
        assert body["error"]["code"] == "INVALID_PARAM"
        assert body["error"]["field"] == "id"
