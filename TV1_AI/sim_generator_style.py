import random
import joblib
import pandas as pd
import fraud_engine as fe

random.seed(2026)  # cố định trước, KHÔNG đổi sau khi thấy kết quả
tx = fe.prepare_tx(pd.read_csv("transactions.csv"))
camps = pd.read_csv("campaigns.csv")
bl = set(pd.read_csv("blacklist.csv")["wallet"])
bundle = joblib.load("model.joblib")


def wallet():
    return "0x" + "".join(random.choices("0123456789abcdef", k=8))


def attack(camp):
    """Mẫu wash 'ví mẹ' theo make_wash trong generate_data_hard.py."""
    start = pd.Timestamp(camp["start_time"])
    k = random.randint(3, 12)
    window = random.choice([24, 48, 72, 96, 168])
    mother = wallet()
    rows = []
    for _ in range(k):
        c = wallet()
        rows.append({"timestamp": start + pd.Timedelta(hours=random.uniform(0, 6)),
                     "from_wallet": mother, "to_wallet": c,
                     "amount_eth": random.uniform(1, 14), "tx_type": "transfer"})
        for _ in range(random.randint(1, 15)):
            rows.append({"timestamp": start + pd.Timedelta(hours=random.uniform(3, window)),
                         "from_wallet": c, "to_wallet": camp["creator_wallet"],
                         "amount_eth": random.uniform(0.2, 1.8), "tx_type": "donate"})
    d = pd.DataFrame(rows)
    d["campaign_id"] = camp["campaign_id"]
    return d, k


out = []
for camp in camps[camps.scenario == "clean"].head(30).to_dict("records"):
    base = tx[tx.campaign_id == camp["campaign_id"]]
    fake, k = attack(camp)
    r0 = fe.analyze(camp, base, bl, bundle)
    r1 = fe.analyze(camp, pd.concat([base, fake], ignore_index=True), bl, bundle)
    out.append({"id": camp["campaign_id"], "vi_con": k, "truoc": r0["risk_score"],
                "sau": r1["risk_score"], "action": fe.action_for(r1["risk_score"])})
res = pd.DataFrame(out)
print(res.to_string(index=False))
print(res.action.value_counts())
print("sau: TB", round(res.sau.mean(), 1), "min", res.sau.min(), "max", res.sau.max())