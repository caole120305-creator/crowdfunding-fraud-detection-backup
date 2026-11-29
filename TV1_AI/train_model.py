"""
T3.1 - Huấn luyện mô hình phát hiện gian lận + xuất điểm rủi ro 0-100  (bản dùng fraud_engine)
Cần: pandas, networkx, scikit-learn, joblib
Chạy:  python train_model.py
Đầu vào : campaigns.csv, transactions.csv, blacklist.csv   (do generate_data.py tạo)
          fraud_engine.py                                  (cùng thư mục)
Đầu ra  : campaign_features.csv  (bảng đặc trưng, thay cho file cũ)
          model.joblib           (mô hình đã học, api.py dùng)
          risk_scores.json       (điểm từng chiến dịch, đúng định dạng RiskScore trong schema.json)
          eval_predictions.csv   (điểm + nhãn thật, dùng cho phần thực nghiệm T5.2)
"""
import json

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split

import fraud_engine as fe

tx = fe.prepare_tx(pd.read_csv("transactions.csv"))
camps = pd.read_csv("campaigns.csv")
blacklist = set(pd.read_csv("blacklist.csv")["wallet"])

# ---------- 1) Tính đặc trưng + ví nghi vấn cho từng chiến dịch ----------
rows, suspects_by_campaign = [], {}
for c in camps.to_dict("records"):
    d = tx[tx.campaign_id == c["campaign_id"]]
    feats = fe.extract_features(c, d, blacklist)
    sus, blk = fe.find_suspects(c["creator_wallet"], d, blacklist)
    suspects_by_campaign[c["campaign_id"]] = sorted(sus | blk)
    rows.append({"campaign_id": c["campaign_id"], **feats,
                 "scenario": c["scenario"], "is_fraud": c["is_fraud"]})
df = pd.DataFrame(rows)
df.to_csv("campaign_features.csv", index=False)
print(f"Đã tính đặc trưng cho {len(df)} chiến dịch -> campaign_features.csv")

X, y = df[fe.FEATURES], df["is_fraud"]


def new_model():
    return RandomForestClassifier(n_estimators=200, random_state=42, class_weight="balanced")


# ---------- 2) Chia 70% học / 30% thi, rồi chấm ----------
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.3, random_state=42, stratify=y)
m = new_model().fit(X_tr, y_tr)
pred = m.predict(X_te)
print("\n=== KẾT QUẢ TRÊN TẬP TEST (30% dữ liệu mô hình chưa thấy) ===")
print("Ma trận nhầm lẫn (hàng = thật, cột = đoán; [sạch, gian lận]):")
print(confusion_matrix(y_te, pred))
print(classification_report(y_te, pred, target_names=["sạch", "gian lận"], digits=3))

# ---------- 3) Đặc trưng nào quan trọng? ----------
imp = pd.Series(m.feature_importances_, index=fe.FEATURES).sort_values(ascending=False)
print("=== ĐỘ QUAN TRỌNG CỦA TỪNG ĐẶC TRƯNG ===")
print(imp.round(3).to_string())

# ---------- 4) Điểm rủi ro trung thực cho từng chiến dịch (cross-validation) ----------
cv = StratifiedKFold(5, shuffle=True, random_state=42)
proba = cross_val_predict(new_model(), X, y, cv=cv, method="predict_proba")[:, 1]
df["risk_score"] = (proba * 100).round().astype(int)

now = pd.Timestamp.now().isoformat(timespec="seconds")
out = [{"campaign_id": r.campaign_id, "risk_score": int(r.risk_score),
        "risk_level": fe.risk_level(int(r.risk_score)),
        "suspicious_wallets": suspects_by_campaign[r.campaign_id],
        "computed_at": now} for r in df.itertuples()]
with open("risk_scores.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
df[["campaign_id", "scenario", "is_fraud", "risk_score"]].to_csv("eval_predictions.csv", index=False)

print("\n=== ĐIỂM RỦI RO TRUNG BÌNH THEO KỊCH BẢN ===")
print(df.groupby("scenario")["risk_score"].mean().round(1).to_string())
print(f"\nSố chiến dịch có điểm > {fe.FREEZE_THRESHOLD} (bị khóa rút tiền): "
      f"{(df.risk_score > fe.FREEZE_THRESHOLD).sum()} / {len(df)}")

# ---------- 5) Lưu mô hình cuối (học trên toàn bộ dữ liệu) ----------
joblib.dump({"model": new_model().fit(X, y), "features": fe.FEATURES}, "model.joblib")
print("\nĐã tạo: campaign_features.csv, model.joblib, risk_scores.json, eval_predictions.csv")