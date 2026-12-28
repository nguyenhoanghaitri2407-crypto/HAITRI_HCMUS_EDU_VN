"""Bộ test 'chỉ kiểm tra status code' dùng để đối chứng hiệu quả phát hiện lỗi trong phân tích Mutant."""


class TestStatusOnly:
    def test_list_dishes(self, api):
        assert api.get("/dishes").status_code == 200

    def test_detail_dish(self, api):
        assert api.get("/dishes/8").status_code == 200

    def test_create_dish(self, create_dish):
        assert create_dish().status_code == 201

    def test_create_and_cancel_order(self, api, sv1_headers, new_dish, order):
        r = order(sv1_headers, [{"dish_id": new_dish["id"], "quantity": 2}])
        assert r.status_code == 201
        oid = r.json()["id"]
        assert api.get(f"/orders/{oid}", headers=sv1_headers).status_code == 200
        assert api.post(f"/orders/{oid}/cancel", headers=sv1_headers).status_code == 200

    def test_delete_dish(self, api, staff_headers, new_dish):
        assert api.delete(f"/dishes/{new_dish['id']}", headers=staff_headers).status_code == 204
