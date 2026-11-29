import pandas as pd

ev = pd.read_csv("eval_predictions.csv")
feat = pd.read_csv("campaign_features.csv")
df = ev.merge(feat, on=["campaign_id", "scenario", "is_fraud"])

missed = df[(df.is_fraud == 1) & (df.risk_score <= 80)]
print(f"Số chiến dịch gian lận bị sót (điểm <= 80): {len(missed)}\n")
cols = ["campaign_id", "scenario", "risk_score", "tx_per_donor",
        "funded_donor_ratio", "avg_donation", "creator_prev_failed", "from_blacklist"]
print(missed[cols].to_string(index=False))