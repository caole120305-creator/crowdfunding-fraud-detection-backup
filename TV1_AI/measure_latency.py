"""
T5.2 - Đo độ trễ của API /predict trên toàn bộ chiến dịch
Cách dùng: bật API ở một terminal (python -m uvicorn api:app), rồi ở terminal KHÁC chạy:
    python measure_latency.py
Đầu ra: in bảng thống kê + lưu latency_results.csv
Chỉ dùng thư viện có sẵn của Python, không cần cài thêm.
"""
import csv
import json
import statistics
import time
import urllib.request

BASE = "http://127.0.0.1:8000"


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req) as r:
        payload = json.load(r)
        server_ms = float(r.headers["X-Process-Time-ms"])
    return (time.perf_counter() - t0) * 1000, server_ms, payload


def stats(values):
    v = sorted(values)
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    return {"trung bình": statistics.mean(v), "trung vị": statistics.median(v),
            "p95": p95, "nhỏ nhất": v[0], "lớn nhất": v[-1]}


ids = [c["campaign_id"] for c in call("GET", "/campaigns")[2]]
call("POST", "/predict", {"campaign_id": ids[0]})  # gọi làm nóng 1 lần, không tính

rows = []
for cid in ids:
    total, server, p = call("POST", "/predict", {"campaign_id": cid})
    g_total, g_server, _ = call("GET", f"/graph/{cid}")
    rows.append({"campaign_id": cid, "predict_total_ms": round(total, 1),
                 "predict_server_ms": server, "graph_total_ms": round(g_total, 1),
                 "risk_score": p["risk_score"]})

with open("latency_results.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

print(f"Đã đo {len(rows)} chiến dịch (đã bỏ 1 lần gọi làm nóng)\n")
for label, key in [("/predict - tổng thời gian client thấy (ms)", "predict_total_ms"),
                   ("/predict - thời gian xử lý trong server (ms)", "predict_server_ms"),
                   ("/graph   - tổng thời gian client thấy (ms)", "graph_total_ms")]:
    s = stats([r[key] for r in rows])
    print(label)
    print("  " + " | ".join(f"{k}: {v:.1f}" for k, v in s.items()))
print("\nĐã lưu: latency_results.csv")