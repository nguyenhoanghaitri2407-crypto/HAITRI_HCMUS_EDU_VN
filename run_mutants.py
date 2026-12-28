"""Chạy kiểm thử đột biến (Mutation Testing) trên EduCanteen API v2 ở cổng 8200."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

from api_server import start_server, stop_server

TESTS = ["test_dishes.py", "test_staff.py", "test_orders.py"]

MUTANTS = [
    (
        "M1: available luôn True khi stock = 0",
        'return {**dish, "available": dish["stock"] > 0}',
        'return {**dish, "available": dish["stock"] >= 0}',
        "Giá trị (available = stock > 0)",
    ),
    (
        "M2: bỏ kiểm tra giá chia hết 1.000",
        "is_int(v, 1_000, 200_000) and v % 1_000 == 0",
        "is_int(v, 1_000, 200_000)",
        "Negative validation (price=1.500)",
    ),
    (
        "M3: tính sai line_total (quên nhân quantity)",
        '"line_total": line["quantity"] * dish["price"]',
        '"line_total": dish["price"]',
        "Giá trị tính toán (line_total, total)",
    ),
    (
        "M4: hủy đơn không trả lại tồn kho",
        'DISHES[line["dish_id"]]["stock"] += line["quantity"]',
        "pass",
        "Trạng thái server (GET stock sau cancel)",
    ),
    (
        "M5: DELETE trả 200 thay vì 204",
        "return Response(status_code=204)",
        'return {"deleted": did}',
        "Status code (204 No Content)",
    ),
    (
        "M6: khóa tài khoản sau 4 lần sai thay vì 3",
        "MAX_FAILED = 3",
        "MAX_FAILED = 4",
        "Edge test khóa tài khoản (SV3 lần 4)",
    ),
    (
        "M7: bỏ kiểm tra BOLA ở GET /orders/{id}",
        '    if user["role"] != "STAFF" and order["student_id"] != user["id"]:\n'
        '        return error(403, "FORBIDDEN", "Không phải đơn của bạn")\n'
        "    return order",
        "    return order",
        "Auth / BOLA test (SV2 xem đơn SV1 -> 403)",
    ),
]


def run_against_mutant(files, port=8200):
    """Chạy pytest trên canteen_api_mut ở cổng riêng, trả về (killed, reqs, failed_tests)."""
    proc = start_server("canteen_api_mut", port, log_file="mutant.log", quiet=True)
    try:
        env = {**os.environ, "API_BASE": f"http://127.0.0.1:{port}"}
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=no", "--color=no", "-p", "no:cacheprovider", *files],
            capture_output=True,
            text=True,
            env=env,
        )
    finally:
        stop_server(proc)
    failed_lines = [ln for ln in done.stdout.splitlines() if ln.startswith("FAILED ")]
    reqs = sorted({f"REQ-{m.group(1)}" for ln in failed_lines if (m := re.search(r"TestReq(\d+)", ln))})
    tests = [ln.replace("FAILED ", "").split(" - ")[0] for ln in failed_lines]
    return done.returncode != 0, reqs, tests


def evaluate_mutants(source_path="canteen_api.py", port=8200):
    source = Path(source_path).read_text(encoding="utf-8")
    mut_file = Path("canteen_api_mut.py")
    rows = []
    try:
        for name, old, new, layer in MUTANTS:
            assert source.count(old) == 1, f"Không khớp duy nhất 1 chỗ cho {name}"
            mut_file.write_text(source.replace(old, new, 1), encoding="utf-8")
            full_killed, reqs, failed_tests = run_against_mutant(TESTS, port=port)
            status_killed, _, _ = run_against_mutant(["demo_status_only.py"], port=port)
            rows.append({
                "mutant": name,
                "bộ test đầy đủ": "KILLED" if full_killed else "SURVIVED",
                "chỉ kiểm tra status": "KILLED" if status_killed else "SURVIVED",
                "REQ phát hiện": ", ".join(reqs) if reqs else "—",
                "số test FAIL": len(failed_tests),
                "lớp assertion phát hiện": layer,
                "test mẫu phát hiện": failed_tests[0] if failed_tests else "—",
            })
    finally:
        if mut_file.exists():
            mut_file.unlink()
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = evaluate_mutants()
    print(df[["mutant", "bộ test đầy đủ", "chỉ kiểm tra status", "REQ phát hiện", "số test FAIL"]].to_string(index=False))
    Path("reports").mkdir(exist_ok=True)
    df.to_csv("reports/mutants.csv", index=False, encoding="utf-8-sig")
    Path("reports/mutants.json").write_text(df.to_json(orient="records", force_ascii=False, indent=2), encoding="utf-8")
