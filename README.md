# STLab04 — API & REST API Testing (EduCanteen API)

Bộ kiểm thử tự động REST API cho **EduCanteen API** (hệ thống đặt món căng tin trường học) theo quy trình chuẩn:
**Requirement → Test Data → API Test (AAA + 5 lớp assertion) → Test Report v1 → Defect Report → Fix & Regression v2 → Mutation Testing**.

> **Sinh viên**: `Nguyễn Hoàng Hải Trí` | **MSSV**: `23110215` | **Lớp**: `Software Testing — HCMUS`  
> **Môn học**: Software Testing — STLab04 Assignment  
> **GitHub Repository**: https://github.com/nguyenhoanghaitri2407-crypto/HAITRI_HCMUS_EDU_VN

---

## 1. Cấu trúc repository

```text
STLab04_EduCanteen/
├── 23110215_NguyenHoangHaiTri_STLab04.ipynb   # Notebook đã chạy đầy đủ từ đầu đến cuối (còn output)
├── 23110215_NguyenHoangHaiTri_STLab04.pdf     # Báo cáo Assignment đầy đủ (Phần 1–4 + Evidence E01–E12)
├── canteen_api.py                     # EduCanteen API v2 (đã sửa 6 defect)
├── canteen_api_v1.py                  # EduCanteen API v1 gốc (lưu làm bằng chứng đối chiếu)
├── api_server.py                      # Tiện ích bật/tắt uvicorn chạy nền (giữ nguyên từ khung)
├── test_report.py                     # Sinh báo cáo Excel/HTML/CSV/XML/PNG (giữ nguyên từ khung)
├── schemas.py                         # JSON Schema: DISH, DISH_PAGE, LOGIN, ORDER_ITEM, ORDER, ERROR
├── conftest.py                        # ApiClient, biến môi trường, fixture token session, factory có yield
├── test_dishes.py                     # 31 test cho REQ-01 → REQ-03
├── test_staff.py                      # 48 test cho REQ-04 → REQ-07
├── test_orders.py                     # 53 test cho REQ-08 → REQ-12
├── demo_status_only.py                # Bộ test đối chứng chỉ kiểm tra status code (cho Mutation Testing)
├── run_mutants.py                     # Script chạy 7 mutant trên v2 ở cổng 8200
├── reports/
│   ├── v1/                            # Test Report v1 (132 test: 120 PASS, 12 FAIL, 0 BLOCKED)
│   ├── v2/                            # Test Report v2 (132 test: 132 PASS, 0 FAIL, 0 BLOCKED)
│   └── mutants.csv                    # Kết quả 7 mutant trên v2 (7/7 KILLED vs 1/7 status-only)
├── evidence/                          # Ảnh minh chứng E01 → E12 dùng trong PDF Report
├── requirements.txt                   # Thư viện Python cần thiết
├── .env.example                       # Mẫu biến môi trường (không chứa mật khẩu/token thật)
└── .gitignore
```

---

## 2. Hướng dẫn chạy từ môi trường sạch

### Bước 1: Cài đặt thư viện
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### Bước 2: Thiết lập biến môi trường
Sao chép `.env.example` và đặt biến môi trường cho 4 tài khoản test và địa chỉ API (không ghi cứng vào code test):

```powershell
# PowerShell
$env:API_BASE = "http://127.0.0.1:8000"
$env:STAFF_EMAIL = "staff@edu.vn"; $env:STAFF_PASSWORD = "<STAFF_PASSWORD>"
$env:SV1_EMAIL   = "sv01@edu.vn";  $env:SV1_PASSWORD   = "<SV1_PASSWORD>"
$env:SV2_EMAIL   = "sv02@edu.vn";  $env:SV2_PASSWORD   = "<SV2_PASSWORD>"
$env:SV3_EMAIL   = "sv03@edu.vn";  $env:SV3_PASSWORD   = "<SV3_PASSWORD>"
```

### Bước 3: Chạy API và thực thi bộ kiểm thử
```bash
# Terminal 1: bật EduCanteen API v2 (hoặc dùng canteen_api_v1:app để tái hiện lỗi v1)
python -m uvicorn canteen_api:app --host 127.0.0.1 --port 8000

# Terminal 2: chạy toàn bộ 132 API test
pytest -p no:cacheprovider -v test_dishes.py test_staff.py test_orders.py
```

### Bước 4: Chạy Mutation Testing trên v2
```bash
python run_mutants.py
```

Hoặc mở trực tiếp `23110215_NguyenHoangHaiTri_STLab04.ipynb` trên Google Colab / Jupyter và chọn **Run All** — notebook tự động cài gói, chạy v1, xuất `reports/v1`, xác nhận lỗi, vá thành v2, xuất `reports/v2`, kiểm chứng tính độc lập và chạy 7 mutant.

---

## 3. Tóm tắt kết quả kiểm thử (v1 vs v2)

| Phiên bản | Executed | PASS | FAIL | BLOCKED | Pass Rate | Req Covered | Avg Time | Max Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **EduCanteen API v1** (chưa sửa) | 132 | 120 | 12 | 0 | 90.9% | 12/12 | 15.2 ms | 60.0 ms |
| **EduCanteen API v2** (đã sửa 6 defect) | 132 | 132 | 0 | 0 | **100.0%** | **12/12** | 10.2 ms | 82.0 ms |

- **Phân loại test**: 26 Positive, 84 Negative, 22 Edge (trong đó có 20 Auth/BOLA test, 16 hàm `@pytest.mark.parametrize`, 0 `UNMAPPED`, 0 `other`).
- **Độc lập test**: Chạy lại 2 lần liên tiếp trên cùng một server v2 (trừ test khóa tài khoản SV3) đều đạt **131/131 PASS**.

---

## 4. Danh mục 6 Defect phát hiện trên v1

| Defect ID | REQ liên quan | Tóm tắt lỗi | Mức độ |
|---|---|---|---|
| **DEF-01** | REQ-01, REQ-12 | `GET /dishes?limit=abc` hoặc `limit=""` trả `500 INTERNAL_ERROR` thay vì `422 INVALID_PARAM` do dùng `int(limit)` | Major |
| **DEF-02** | REQ-03, REQ-06, REQ-09 | Món hết hàng (`stock = 0`) vẫn trả `available = true` do `public(dish)` so sánh `stock >= 0` thay vì `stock > 0` | Major |
| **DEF-03** | REQ-05 | `DELETE /dishes/{id}` thiếu kiểm tra vai trò `"STAFF"`, cho phép `STUDENT` xóa món (`204`) thay vì `403 FORBIDDEN` (BFLA) | Critical |
| **DEF-04** | REQ-09 | `POST /orders` trừ kho ngay trong vòng lặp kiểm tra từng món; khi món sau trả `409`/`404`, món trước vẫn bị mất kho (không nguyên tử) | Critical |
| **DEF-05** | REQ-11 | `POST /orders/{id}/cancel` thiếu kiểm tra chủ sở hữu, cho phép SV2 hủy đơn của SV1 (`200`) thay vì `403 FORBIDDEN` (BOLA) | Critical |
| **DEF-06** | REQ-12 | `PATCH /orders/{id}/status` với body `{}` trên đơn `CANCELLED`/`DONE` gây `KeyError -> 500` thay vì `409 INVALID_TRANSITION` | Major |

---

## 5. Kết quả Mutation Testing (trên v2)

- **Bộ test đầy đủ (132 test)**: **7/7 KILLED (100.0%)**
- **Bộ test chỉ kiểm tra status code (`demo_status_only.py`)**: **1/7 KILLED (14.3%)** — bỏ sót 6/7 lỗi về giá trị, validation biên, tính tổng tiền, trạng thái tồn kho, khóa tài khoản và BOLA.

---

## 6. Bảo mật cấu hình

- Không có mật khẩu, access token hay URL môi trường thật nào được ghi cứng trong `conftest.py` và các file `test_*.py`.
- Toàn bộ cấu hình đọc từ biến môi trường (`os.environ`); các file chứa bí mật cục bộ (`.env`) được loại trừ trong `.gitignore`.
