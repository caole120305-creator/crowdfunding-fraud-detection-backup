"""
T1.3 (bản 3 - KHÓ) - Sinh dữ liệu mô phỏng crowdfunding, sạch và gian lận CHỒNG LẤN
Chạy:  python generate_data_hard.py
Đầu ra: thư mục data_hard/ gồm campaigns.csv, transactions.csv, blacklist.csv
        (cùng cột, cùng định dạng, cùng 3 kịch bản như bản cũ; chỉ khó hơn)

GIỮ NGUYÊN so với định hướng nhóm:
  - 3 kịch bản: clean / wash_trading / scammer
  - tx_type chỉ có donate | transfer, đúng schema.json
  - Không thêm đặc trưng mới, không đổi fraud_engine.py / train_model.py / experiments.py

KHÓ HƠN ở chỗ:
  - Sạch có hành vi GIỐNG gian lận: công ty chuyển tiền cho nhân viên donate, bạn bè được cấp
    vốn rồi donate nhiều lần, cộng đồng trung thành, viral, nhà hảo tâm lớn, chủ từng thất bại 3 lần,
    đôi khi từng nhận tiền từ ví đen.
  - Gian lận có hành vi GIỐNG sạch: wash tự cấp vốn / cấp vốn qua ví trung gian / rải đều cả chiến dịch /
    bị người thật pha loãng; scammer có thể chưa có tiền án, không dùng ví đen, hoặc có vài ví con nhỏ.
  - Thời lượng và mục tiêu gọi vốn cùng một phân phối cho cả 3 loại (không lộ nhãn).
"""
import os
import random
from datetime import datetime, timedelta

import pandas as pd

SEED = 2026
OUT = "."
WALLET_LEN = 8                     # đổi thành 40 nếu muốn khớp địa chỉ Ganache (schema.json chấp nhận cả hai)
N_CLEAN, N_WASH, N_SCAM = 180, 60, 60

random.seed(SEED)
START = datetime(2026, 1, 1)
_used = set()


def new_wallet():
    while True:
        w = "0x" + "".join(random.choices("0123456789abcdef", k=WALLET_LEN))
        if w not in _used:
            _used.add(w)
            return w


campaigns, transactions = [], []


def add_tx(ts, src, dst, amount, cid, tx_type, scenario, is_fraud):
    transactions.append({
        "tx_id": "", "timestamp": ts, "from_wallet": src, "to_wallet": dst,
        "amount_eth": round(max(amount, 0.01), 4), "campaign_id": cid,
        "tx_type": tx_type, "scenario": scenario, "is_fraud": is_fraud,
    })


def add_campaign(cid, creator, goal, start, days, prev_failed, scenario, is_fraud):
    campaigns.append({
        "campaign_id": cid, "creator_wallet": creator, "goal_eth": goal,
        "start_time": start, "end_time": start + timedelta(days=days),
        "creator_prev_failed": prev_failed, "scenario": scenario, "is_fraud": is_fraud,
    })


blacklist = [new_wallet() for _ in range(8)]
real_donors = [new_wallet() for _ in range(600)]


# ---------- phần dùng chung: CẢ 3 loại cùng phân phối ----------
def pick_start():
    return START + timedelta(days=random.randint(0, 60))


def pick_days():
    return random.choice([20, 30, 30, 45])


def pick_goal():
    return random.randint(15, 120)


def donation_amount():
    r = random.random()
    if r < 0.80:
        return random.uniform(0.05, 1.5)
    if r < 0.95:
        return random.uniform(1.5, 3.0)
    return random.uniform(3.0, 6.0)


def amount_fn(big_p):
    """Hàm sinh số tiền: với xác suất big_p thì donate lớn (2-7 ETH)."""
    return lambda: random.uniform(2, 7) if random.random() < big_p else donation_amount()


def organic_donations(cid, creator, start, days, scenario, tx_fraud,
                      n_donors, rush_p=0.0, repeat_p=0.10, amt=donation_amount):
    """Donate của 'người thật'. rush_p = xác suất donate rơi vào 48h đầu; repeat_p = xác suất donate 2-4 lần."""
    donors = random.sample(real_donors, n_donors)
    for d in donors:
        n = random.randint(2, 4) if random.random() < repeat_p else 1
        for _ in range(n):
            if random.random() < rush_p:
                ts = start + timedelta(hours=random.uniform(0, 48))
            else:
                ts = start + timedelta(days=random.uniform(0, days))
            add_tx(ts, d, creator, amt(), cid, "donate", scenario, tx_fraud)
    return donors


# ---------------------------------------------------------------
# KỊCH BẢN 1: SẠCH (nhiều hành vi trông giống gian lận)
# ---------------------------------------------------------------
def make_clean(cid):
    creator = new_wallet()
    start, days = pick_start(), pick_days()
    add_campaign(cid, creator, pick_goal(), start, days,
                 random.choice([0, 0, 0, 0, 1, 1, 2, 3]), "clean", 0)   # có người sạch từng thất bại 3 lần

    small = random.random() < 0.25                       # chiến dịch nhỏ: ít người, tín hiệu nhiễu
    n_donors = random.randint(6, 20) if small else random.randint(20, 120)
    viral = random.random() < 0.25                       # viral: dồn donate 48h đầu
    loyal = random.random() < 0.20                       # cộng đồng trung thành: donate lặp lại nhiều
    big_p = random.uniform(0.0, 0.35) if random.random() < 0.20 else 0.0   # có nhà hảo tâm lớn
    donors = organic_donations(cid, creator, start, days, "clean", 0, n_donors,
                               rush_p=0.45 if viral else 0.0,
                               repeat_p=0.35 if loyal else 0.10, amt=amount_fn(big_p))

    if random.random() < 0.15:                           # nhà tài trợ hỗ trợ vài người donate
        sponsor = new_wallet()
        for p in random.sample(donors, min(len(donors), random.randint(3, 6))):
            add_tx(start - timedelta(hours=random.uniform(1, 48)), sponsor, p,
                   random.uniform(0.5, 2.0), cid, "transfer", "clean", 0)

    if random.random() < 0.40:                           # bạn bè được chuyển tiền, một nửa donate thêm lần nữa
        for friend in random.sample(donors, min(len(donors), random.randint(1, 6))):
            add_tx(start - timedelta(hours=random.uniform(1, 24)), creator, friend,
                   random.uniform(0.5, 2.0), cid, "transfer", "clean", 0)
            if random.random() < 0.5:
                for _ in range(random.randint(1, 2)):
                    add_tx(start + timedelta(days=random.uniform(0, days)), friend, creator,
                           donation_amount(), cid, "donate", "clean", 0)

    if random.random() < 0.08:                           # chiến dịch công ty: 1 ví cấp tiền cho 5-15 nhân viên donate dồn dập
        company = new_wallet()
        for _ in range(random.randint(5, 15)):
            emp = new_wallet()
            add_tx(start - timedelta(hours=random.uniform(1, 12)), company, emp,
                   random.uniform(0.3, 1.5), cid, "transfer", "clean", 0)
            for _ in range(random.randint(1, 3)):
                add_tx(start + timedelta(hours=random.uniform(0, 72)), emp, creator,
                       random.uniform(0.2, 1.0), cid, "donate", "clean", 0)

    if random.random() < 0.04:                           # từng nhận tiền từ ví đen vì lý do không liên quan
        add_tx(start - timedelta(hours=random.uniform(1, 72)), random.choice(blacklist), creator,
               random.uniform(1, 5), cid, "transfer", "clean", 0)


# ---------------------------------------------------------------
# KỊCH BẢN 2: WASH TRADING / SYBIL (nhiều biến thể khó bắt)
# ---------------------------------------------------------------
def make_wash(cid):
    creator = new_wallet()
    start, days = pick_start(), pick_days()
    add_campaign(cid, creator, pick_goal(), start, days,
                 random.choice([0, 0, 0, 1, 1, 2, 3]), "wash_trading", 1)

    children = [new_wallet() for _ in range(random.randint(3, 12))]
    mode = random.choices(["mother", "stealth", "layered", "blacklist"], weights=[45, 25, 20, 10])[0]

    def fund(funder, targets):
        for c in targets:
            add_tx(start + timedelta(hours=random.uniform(0, 6)), funder, c,
                   random.uniform(1, 14), cid, "transfer", "wash_trading", 1)

    if mode == "mother":                                  # ví mẹ cấp vốn trực tiếp
        fund(new_wallet(), children)
    elif mode == "stealth":                               # chủ dự án tự cấp vốn, không có ví mẹ
        fund(creator, children)
    elif mode == "layered":                               # mẹ -> 2 ví trung gian -> ví con
        mother = new_wallet()
        relays = [new_wallet(), new_wallet()]
        for r in relays:
            add_tx(start + timedelta(hours=random.uniform(0, 2)), mother, r,
                   random.uniform(10, 40), cid, "transfer", "wash_trading", 1)
        half = len(children) // 2
        fund(relays[0], children[:half])
        fund(relays[1], children[half:])
    else:                                                 # ví đen cấp vốn cho ví con
        fund(random.choice(blacklist), children)

    spread = random.random() < 0.30                       # 30% rải đều cả chiến dịch để né tín hiệu dồn dập
    window = days * 24 if spread else random.choice([24, 48, 72, 96, 168])
    for c in children:
        for _ in range(random.randint(1, 15)):            # có ví con chỉ donate 1 lần
            add_tx(start + timedelta(hours=random.uniform(3, window)), c, creator,
                   random.uniform(0.2, 1.8), cid, "donate", "wash_trading", 1)

    organic_donations(cid, creator, start, days, "wash_trading", 0,   # người thật lẫn vào, pha loãng mạnh
                      random.randint(5, 150), rush_p=random.choice([0.0, 0.0, 0.2]))


# ---------------------------------------------------------------
# KỊCH BẢN 3: SCAMMER (không phải ai cũng lộ tiền án)
# ---------------------------------------------------------------
def make_scammer(cid):
    creator = new_wallet()
    start, days = pick_start(), pick_days()
    add_campaign(cid, creator, pick_goal(), start, days,
                 random.choice([0, 0, 1, 1, 2, 2, 3, 3, 4, 5]), "scammer", 1)   # có scammer mới, chưa thất bại lần nào

    if random.random() < 0.40:                            # chỉ 40% nhận tiền từ ví đen
        for _ in range(random.randint(1, 3)):
            add_tx(start + timedelta(hours=random.uniform(0, 5)), random.choice(blacklist),
                   creator, random.uniform(3, 15), cid, "transfer", "scammer", 1)

    if random.random() < 0.35:                            # 35% dùng thêm vài ví con nhỏ (lai wash)
        funder = creator if random.random() < 0.5 else new_wallet()
        for _ in range(random.randint(1, 3)):
            c = new_wallet()
            add_tx(start + timedelta(hours=random.uniform(0, 12)), funder, c,
                   random.uniform(1, 6), cid, "transfer", "scammer", 1)
            for _ in range(random.randint(1, 6)):
                add_tx(start + timedelta(days=random.uniform(0, days)), c, creator,
                       random.uniform(0.5, 2.0), cid, "donate", "scammer", 1)

    organic_donations(cid, creator, start, days, "scammer", 1, random.randint(8, 60),
                      rush_p=0.4 if random.random() < 0.30 else 0.0,
                      amt=amount_fn(random.uniform(0.05, 0.9)))


# ---------------------------------------------------------------
plan = ["clean"] * N_CLEAN + ["wash_trading"] * N_WASH + ["scammer"] * N_SCAM
random.shuffle(plan)
makers = {"clean": make_clean, "wash_trading": make_wash, "scammer": make_scammer}
for i, kind in enumerate(plan, start=1):
    makers[kind](f"C{i:03d}")

os.makedirs(OUT, exist_ok=True)
tx_df = pd.DataFrame(transactions).sort_values("timestamp").reset_index(drop=True)
tx_df["tx_id"] = [f"TX{i + 1:05d}" for i in range(len(tx_df))]
camp_df = pd.DataFrame(campaigns).sort_values("campaign_id").reset_index(drop=True)
pd.DataFrame({"wallet": blacklist}).to_csv(os.path.join(OUT, "blacklist.csv"), index=False)
tx_df.to_csv(os.path.join(OUT, "transactions.csv"), index=False)
camp_df.to_csv(os.path.join(OUT, "campaigns.csv"), index=False)

print(f"Đã ghi vào thư mục {OUT}/")
print(f"Số chiến dịch : {len(camp_df)}")
print(f"Số giao dịch  : {len(tx_df)}")
print("\nChiến dịch theo kịch bản:")
print(camp_df.groupby("scenario").size().to_string())
print("\nSố lần thất bại trước đó (hàng = kịch bản) - xem mức chồng lấn:")
print(pd.crosstab(camp_df.scenario, camp_df.creator_prev_failed).to_string())
bl = tx_df[tx_df.from_wallet.isin(blacklist)].groupby("scenario").campaign_id.nunique()
print("\nSố chiến dịch có nhận tiền từ ví đen:")
print(bl.reindex(["clean", "wash_trading", "scammer"]).fillna(0).astype(int).to_string())