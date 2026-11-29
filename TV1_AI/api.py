"""
T3.3 + T5.1 - API chấm điểm rủi ro và mô phỏng tấn công (FastAPI)
Cần: fastapi, uvicorn, pandas, networkx, scikit-learn, joblib
Chạy:  python -m uvicorn api:app --reload
Mở trình duyệt:  http://127.0.0.1:8000/docs   (trang thử API có sẵn)

Đầu vào (cùng thư mục): fraud_engine.py, model.joblib,
                        transactions.csv, campaigns.csv, blacklist.csv
Các endpoint:
  GET  /health               kiểm tra API còn sống
  GET  /campaigns            danh sách chiến dịch (cho web)
  POST /predict              chấm điểm rủi ro 1 chiến dịch  -> RiskScore trong schema.json
  GET  /graph/{campaign_id}  nút/cạnh đồ thị của chiến dịch -> Graph trong schema.json
  POST /simulate/sybil       mô phỏng tấn công thông đồng, trả điểm TRƯỚC và SAU (cho trang Mô phỏng)
Mỗi phản hồi có header X-Process-Time-ms = thời gian xử lý (dùng cho phần đo độ trễ T5.2).
"""
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import fraud_engine as fe

HERE = Path(__file__).parent
state = {}


@asynccontextmanager
async def lifespan(app):
    # Chạy 1 lần lúc khởi động: nạp dữ liệu và mô hình vào bộ nhớ
    state["tx"] = fe.prepare_tx(pd.read_csv(HERE / "transactions.csv"))
    camps = pd.read_csv(HERE / "campaigns.csv")
    state["camps"] = {c["campaign_id"]: c for c in camps.to_dict("records")}
    state["blacklist"] = set(pd.read_csv(HERE / "blacklist.csv")["wallet"])
    state["bundle"] = joblib.load(HERE / "model.joblib")
    yield


app = FastAPI(title="Crowdfunding Fraud Detection API", version="1.0", lifespan=lifespan)

# Cho phép trang web (mở bằng Live Server, cổng 5500 chẳng hạn) gọi API.
# Thiếu phần này trình duyệt chặn mọi lời gọi, và giao diện sẽ âm thầm chuyển sang mock.
# expose_headers để JavaScript đọc được X-Process-Time-ms.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    expose_headers=["X-Process-Time-ms"],
)


@app.middleware("http")
async def add_process_time(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time-ms"] = f"{(time.perf_counter() - start) * 1000:.1f}"
    return response


class PredictRequest(BaseModel):
    campaign_id: str = Field(..., examples=["C001"], description="Mã chiến dịch, ví dụ C012")


class SimulateRequest(BaseModel):
    campaign_id: str = Field(..., examples=["C002"], description="Chiến dịch muốn tấn công thử")
    n_wallets: int = Field(10, ge=3, le=50, description="Số ví con tham gia tấn công")


class RiskScoreOut(BaseModel):
    campaign_id: str
    risk_score: int
    risk_level: str
    suspicious_wallets: list[str]
    computed_at: str
    action: str

def run_analysis(campaign_id: str):
    camp = state["camps"].get(campaign_id)
    if camp is None:
        raise HTTPException(status_code=404, detail=f"Không có chiến dịch {campaign_id}")
    tx = state["tx"]
    tx_one = tx[tx.campaign_id == campaign_id]
    return fe.analyze(camp, tx_one, state["blacklist"], state["bundle"])


def _risk_out(r):
    out = {k: r[k] for k in ("campaign_id", "risk_score", "risk_level",
                             "suspicious_wallets", "computed_at")}
    out["action"] = fe.action_for(out["risk_score"])
    return out


def _fake_wallet():
    # Địa chỉ đúng dạng 0x + chữ số hex (khớp schema.json)
    return "0x" + uuid.uuid4().hex[:8]


def _fake_sybil_tx(camp, n):
    """Giao dịch giả theo mẫu wash trading: ví mẹ cấp vốn cho n ví con, ví con donate dồn dập vào chiến dịch."""
    start = pd.Timestamp(camp["start_time"])
    mother = _fake_wallet()
    children = [_fake_wallet() for _ in range(n)]
    rows = []
    for c in children:
        rows.append({"timestamp": start + pd.Timedelta(hours=1), "from_wallet": mother,
                     "to_wallet": c, "amount_eth": 5.0, "tx_type": "transfer"})
        for h in (2, 3):
            rows.append({"timestamp": start + pd.Timedelta(hours=h), "from_wallet": c,
                         "to_wallet": camp["creator_wallet"], "amount_eth": 1.0, "tx_type": "donate"})
    df = pd.DataFrame(rows)
    df["campaign_id"] = camp["campaign_id"]
    return df


@app.get("/health")
def health():
        return {"status": "ok", "campaigns": len(state["camps"]),
            "threshold": fe.FREEZE_THRESHOLD, "kyc_threshold": fe.KYC_THRESHOLD}


@app.get("/campaigns")
def list_campaigns():
    # Không trả scenario / is_fraud (schema.json: chỉ dùng để huấn luyện)
    return [{"campaign_id": c["campaign_id"], "creator_wallet": c["creator_wallet"],
             "goal_eth": float(c["goal_eth"])} for c in state["camps"].values()]


@app.post("/predict", response_model=RiskScoreOut)
def predict(req: PredictRequest):
    return _risk_out(run_analysis(req.campaign_id))


@app.get("/graph/{campaign_id}")
def graph(campaign_id: str):
    return run_analysis(campaign_id)["graph"]


@app.post("/simulate/sybil")
def simulate_sybil(req: SimulateRequest):
    """Chấm điểm trước, thêm giao dịch tấn công GIẢ trong bộ nhớ, chấm điểm sau.
    Không ghi vào transactions.csv và không lên blockchain."""
    camp = state["camps"].get(req.campaign_id)
    if camp is None:
        raise HTTPException(status_code=404, detail=f"Không có chiến dịch {req.campaign_id}")
    base = state["tx"][state["tx"].campaign_id == req.campaign_id]
    before = fe.analyze(camp, base, state["blacklist"], state["bundle"])
    attacked = pd.concat([base, _fake_sybil_tx(camp, req.n_wallets)], ignore_index=True)
    after = fe.analyze(camp, attacked, state["blacklist"], state["bundle"])
    return {
        "campaign_id": req.campaign_id,
        "n_wallets_simulated": req.n_wallets,
        "before": _risk_out(before),
        "after": _risk_out(after),
    }

# Local Hardhat demo integration. Does not change the AI or simulation endpoints.
@app.post("/blockchain/sync")
def blockchain_sync(req: PredictRequest):
    if os.environ.get("CROWDTRUST_CHAIN_DEMO") != "1":
        raise HTTPException(
            status_code=503,
            detail="Chua bat demo blockchain: dat CROWDTRUST_CHAIN_DEMO=1 cho API",
        )
    camp = state["camps"].get(req.campaign_id)
    if camp is None:
        raise HTTPException(status_code=404, detail=f"Khong co chien dich {req.campaign_id}")
    try:
        from chain_bridge import sync_campaign
        return sync_campaign(req.campaign_id, camp["goal_eth"])
    except Exception as exc:
        # Never return a fake on-chain result when Oracle/RPC is unavailable.
        raise HTTPException(status_code=502, detail=f"Blockchain/Oracle chua thanh cong: {exc}") from exc
from hybrid_api import install_hybrid_endpoints
install_hybrid_endpoints(app, state, HERE)
