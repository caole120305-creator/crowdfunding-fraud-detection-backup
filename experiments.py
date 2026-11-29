"""
T3.1 / T5.2 - Thực nghiệm: baseline, ablation đặc trưng đồ thị, nhiều seed, quét ngưỡng
Cần: pandas, scikit-learn      (không cần API, không cần fraud_engine)
Chạy:  python experiments.py
Đầu vào : campaign_features.csv   (do train_model.py hoặc graph_analysis_1.py tạo)
Đầu ra  : in 3 bảng + lưu experiment_results.csv
Cách đánh giá: 5-fold CV lặp với 10 seed khác nhau -> điểm trung thực, có độ lệch chuẩn.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

df = pd.read_csv("campaign_features.csv")
y = df["is_fraud"]

ALL = ["num_wallets", "num_donors", "tx_per_donor", "max_degree_centrality", "max_pagerank",
       "avg_clustering", "max_out_degree_non_creator", "max_cluster_size", "cluster_donate_ratio",
       "ratio_first_48h", "funded_donor_ratio", "from_blacklist", "avg_donation", "creator_prev_failed",
       "funded_amount_share", "creator_funded_share", "has_relay", "max_donor_share"]
GRAPH = ["max_degree_centrality", "max_pagerank", "avg_clustering",
         "max_out_degree_non_creator", "max_cluster_size", "cluster_donate_ratio"]
NO_GRAPH = [f for f in ALL if f not in GRAPH]
SEEDS = range(10)


def rf(seed):
    return RandomForestClassifier(n_estimators=200, random_state=seed, class_weight="balanced")
def hgb(seed):
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05,
                                          class_weight="balanced", random_state=seed)

def lr(seed):
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))


def cv_scores(make_model, feats, seed):
    """Điểm 0-1 của từng chiến dịch, mỗi chiến dịch được chấm khi nằm ngoài tập học."""
    cv = StratifiedKFold(5, shuffle=True, random_state=seed)
    return cross_val_predict(make_model(seed), df[feats], y, cv=cv, method="predict_proba")[:, 1]


def rule_score(d):
    """Baseline luật đơn giản (không học): 1 nếu có ví đen, hoặc chủ thất bại >=3 lần, hoặc >30% donor được chuyển tiền."""
    return ((d.from_blacklist == 1) | (d.creator_prev_failed >= 3) | (d.funded_donor_ratio > 0.3)).astype(float).values


def metrics(score, thr):
    pred = (score * 100 > thr).astype(int)
    return (precision_score(y, pred, zero_division=0), recall_score(y, pred), f1_score(y, pred))


def summarize(name, per_seed):
    a = np.array(per_seed)            # (seed, 3)
    m, s = a.mean(0), a.std(0)
    return {"mô hình": name, "precision": f"{m[0]:.3f}±{s[0]:.3f}", "recall": f"{m[1]:.3f}±{s[1]:.3f}",
            "F1": f"{m[2]:.3f}±{s[2]:.3f}"}


# ---------- Bảng 1: baseline vs mô hình, ngưỡng 50% ----------
print("=== BẢNG 1: SO SÁNH VỚI BASELINE (ngưỡng 50, CV 5-fold x 10 seed) ===")
rule = metrics(rule_score(df) , 50)
rows1 = [summarize("Luật đơn giản (không học)", [rule] * len(SEEDS)),
         summarize("Hồi quy logistic (14 đặc trưng)", [metrics(cv_scores(lr, ALL, s), 50) for s in SEEDS]),
         summarize("Random Forest (14 đặc trưng)", [metrics(cv_scores(rf, ALL, s), 50) for s in SEEDS])]
t1 = pd.DataFrame(rows1); print(t1.to_string(index=False))

# ---------- Bảng 2: ablation đặc trưng đồ thị, ngưỡng 50% ----------
print("\n=== BẢNG 2: ĐẶC TRƯNG ĐỒ THỊ CÓ GIÚP KHÔNG? (Random Forest, ngưỡng 50) ===")
rows2 = [summarize(f"Đủ 14 đặc trưng", [metrics(cv_scores(rf, ALL, s), 50) for s in SEEDS]),
         summarize(f"Bỏ {len(GRAPH)} đặc trưng đồ thị ({len(NO_GRAPH)} còn lại)", [metrics(cv_scores(rf, NO_GRAPH, s), 50) for s in SEEDS]),
         summarize(f"Chỉ {len(GRAPH)} đặc trưng đồ thị", [metrics(cv_scores(rf, GRAPH, s), 50) for s in SEEDS])]
t2 = pd.DataFrame(rows2); print(t2.to_string(index=False))

# ---------- Bảng 3: quét ngưỡng (Random Forest, 14 đặc trưng) ----------
print("\n=== BẢNG 3: QUÉT NGƯỠNG KHÓA RÚT TIỀN (Random Forest, 14 đặc trưng) ===")
scores = [cv_scores(rf, ALL, s) for s in SEEDS]
clean = (y == 0).values
rows3 = []
for thr in [50, 60, 70, 75, 80]:
    per = [metrics(sc, thr) for sc in scores]
    r = summarize(f"ngưỡng {thr}", per)
    wrongly_locked = np.mean([((sc * 100 > thr) & clean).sum() for sc in scores])
    r["sạch bị khóa nhầm (TB/100)"] = f"{wrongly_locked:.1f}"
    rows3.append(r)
t3 = pd.DataFrame(rows3).rename(columns={"mô hình": "ngưỡng"}); print(t3.to_string(index=False))
# ---------- Bảng 4: Random Forest vs HistGradientBoosting ----------
print("\n=== BẢNG 4: RANDOM FOREST vs HISTGRADIENTBOOSTING (CV 5-fold x 10 seed) ===")
print(f"({len(ALL)} đặc trưng; {(y == 0).sum()} chiến dịch sạch, {(y == 1).sum()} gian lận)")
sc_rf = [cv_scores(rf, ALL, s) for s in SEEDS]
sc_hgb = [cv_scores(hgb, ALL, s) for s in SEEDS]
rows4 = []
for name, scs in [("Random Forest", sc_rf), ("HistGradientBoosting", sc_hgb)]:
    for thr in [50, 80]:
        r = summarize(f"{name} | ngưỡng {thr}", [metrics(sc, thr) for sc in scs])
        r["sạch bị khóa nhầm (TB)"] = f"{np.mean([((sc * 100 > thr) & clean).sum() for sc in scs]):.1f}"
        rows4.append(r)
t4 = pd.DataFrame(rows4).rename(columns={"mô hình": "mô hình | ngưỡng"})
print(t4.to_string(index=False))
t1["bảng"], t2["bảng"], t3["bảng"], t4["bảng"] = "1-baseline", "2-ablation", "3-nguong", "4-hgb"
pd.concat([t1, t2, t3, t4], ignore_index=True).to_csv("experiment_results.csv", index=False, encoding="utf-8-sig")
print("\nĐã lưu: experiment_results.csv")