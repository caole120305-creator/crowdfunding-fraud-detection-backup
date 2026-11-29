"""
T1.3 (bản 2) - Sinh dữ liệu mô phỏng crowdfunding, LỚN HƠN và CÓ NHIỄU
Chạy:  python generate_data.py
Đầu ra: campaigns.csv, transactions.csv, blacklist.csv   (cùng định dạng bản cũ,
        nên graph_analysis.py chạy lại được mà KHÔNG cần sửa)

So với bản cũ:
  - 160 chiến dịch (100 sạch / 30 wash trading / 30 scammer) thay vì 17
  - Mỗi chiến dịch có số lượng, số tiền, thời gian NGẪU NHIÊN -> không còn
    cảnh "cả 3 wash giống hệt nhau"
  - Có nhiễu cố ý: chiến dịch sạch nhưng viral, sạch nhưng có bạn bè được
    chuyển tiền, scammer không dùng ví blacklist, wash có người thật lẫn vào...
    => mô hình phải suy luận thật, không thể học thuộc một con số.
"""
import random
from datetime import datetime, timedelta

import pandas as pd

random.seed(42)  # cố định để chạy lại ra cùng dữ liệu

START = datetime(2026, 1, 1)
N_CLEAN, N_WASH, N_SCAM = 100, 30, 30

_used = set()


def new_wallet():
    """Tạo 1 địa chỉ ví giả, đảm bảo không trùng."""
    while True:
        w = "0x" + "".join(random.choices("0123456789abcdef", k=8))
        if w not in _used:
            _used.add(w)
            return w


campaigns, transactions = [], []


def add_tx(ts, src, dst, amount, cid, tx_type, scenario, is_fraud):
    transactions.append({
        "tx_id": "",  # đánh số lại sau khi sắp xếp theo thời gian
        "timestamp": ts,
        "from_wallet": src,
        "to_wallet": dst,
        "amount_eth": round(max(amount, 0.01), 4),
        "campaign_id": cid,
        "tx_type": tx_type,       # donate = đóng góp | transfer = chuyển tiền giữa ví
        "scenario": scenario,
        "is_fraud": is_fraud,     # nhãn thật (1 = gian lận)
    })


def add_campaign(cid, creator, goal, start, days, prev_failed, scenario, is_fraud):
    campaigns.append({
        "campaign_id": cid, "creator_wallet": creator, "goal_eth": goal,
        "start_time": start, "end_time": start + timedelta(days=days),
        "creator_prev_failed": prev_failed, "scenario": scenario, "is_fraud": is_fraud,
    })


blacklist = [new_wallet() for _ in range(8)]
real_donors = [new_wallet() for _ in range(600)]   # "người dùng thật" dùng chung


def donation_amount():
    """Số tiền donate của người thật: đa số nhỏ, thỉnh thoảng lớn."""
    r = random.random()
    if r < 0.80:
        return random.uniform(0.05, 1.5)
    if r < 0.95:
        return random.uniform(1.5, 3.0)
    return random.uniform(3.0, 6.0)          # "cá voi" hiếm


# ---------------------------------------------------------------
# KỊCH BẢN 1: SẠCH (có nhiễu)
# ---------------------------------------------------------------
def make_clean(cid):
    creator = new_wallet()
    start = START + timedelta(days=random.randint(0, 60))
    days = random.choice([20, 30, 30, 45])
    add_campaign(cid, creator, random.randint(15, 80), start, days,
                 random.choice([0, 0, 0, 1, 1, 2]), "clean", 0)

    donors = random.sample(real_donors, random.randint(20, 90))
    viral = random.random() < 0.20            # NHIỄU: 20% chiến dịch sạch bị "viral", dồn nhiều donate đầu kỳ
    for d in donors:
        n = 2 if random.random() < 0.10 else 1   # NHIỄU: 10% người donate 2 lần
        for _ in range(n):
            if viral and random.random() < 0.45:
                ts = start + timedelta(hours=random.uniform(0, 48))
            else:
                ts = start + timedelta(days=random.uniform(0, days))
            add_tx(ts, d, creator, donation_amount(), cid, "donate", "clean", 0)

    if random.random() < 0.15:           # NHIỄU: nhà tài trợ/công ty hỗ trợ nhiều người donate
        sponsor = new_wallet()
        for p in random.sample(donors, min(len(donors), random.randint(3, 6))):
            add_tx(start - timedelta(hours=random.uniform(1, 48)), sponsor, p,
                   random.uniform(0.5, 2.0), cid, "transfer", "clean", 0)

    # NHIỄU: 40% chiến dịch có 1-6 bạn bè/người nhà được chuyển tiền rồi donate (hợp lệ)
    if random.random() < 0.40:
        for friend in random.sample(donors, min(len(donors), random.randint(1, 6))):
            add_tx(start - timedelta(hours=random.uniform(1, 24)), creator, friend,
                   random.uniform(0.5, 2.0), cid, "transfer", "clean", 0)


# ---------------------------------------------------------------
# KỊCH BẢN 2: WASH TRADING / SYBIL (có nhiễu)
# ---------------------------------------------------------------
def make_wash(cid):
    creator = new_wallet()
    mother = new_wallet()
    children = [new_wallet() for _ in range(random.randint(3, 8))]   # 3-8 ví con, không cố định 5
    start = START + timedelta(days=random.randint(0, 60))
    add_campaign(cid, creator, random.randint(20, 80), start, 30,
                 random.choice([0, 0, 1, 2, 3]), "wash_trading", 1)

    stealth = random.random() < 0.30     # NHIỄU: wash tinh vi, chủ dự án tự cấp vốn, không lộ "ví mẹ"
    funder = creator if stealth else mother
    for c in children:   # ví mẹ (hoặc chủ dự án) cấp vốn cho ví con
        add_tx(start + timedelta(hours=random.uniform(0, 3)), funder, c,
               random.uniform(5, 14), cid, "transfer", "wash_trading", 1)

    window = random.choice([24, 48, 72, 96])          # độ dồn dập khác nhau
    for c in children:
        for _ in range(random.randint(2, 20)):
            ts = start + timedelta(hours=random.uniform(3, window))
            add_tx(ts, c, creator, random.uniform(0.5, 1.5), cid, "donate", "wash_trading", 1)

    # Người thật lẫn vào: 5-90 người (nhiều -> tín hiệu bị pha loãng, khó bắt hơn)
    for d in random.sample(real_donors, random.randint(5, 90)):
        ts = start + timedelta(days=random.uniform(0, 30))
        add_tx(ts, d, creator, donation_amount(), cid, "donate", "wash_trading", 0)


# ---------------------------------------------------------------
# KỊCH BẢN 3: SCAMMER LỊCH SỬ XẤU (có nhiễu)
# ---------------------------------------------------------------
def make_scammer(cid):
    creator = new_wallet()
    start = START + timedelta(days=random.randint(0, 60))
    add_campaign(cid, creator, random.randint(40, 120), start, 30,
                 random.choice([1, 1, 2, 2, 3, 3, 4, 5]), "scammer", 1)   # NHIỄU: có scammer chỉ thất bại 1-2 lần

    # NHIỄU: chỉ 55% scammer nhận tiền từ ví blacklist
    if random.random() < 0.55:
        for _ in range(random.randint(1, 3)):
            add_tx(start + timedelta(hours=random.uniform(0, 5)), random.choice(blacklist),
                   creator, random.uniform(3, 15), cid, "transfer", "scammer", 1)

    big_p = random.uniform(0.15, 0.95)   # mỗi scammer có "độ lộ" khác nhau
    for d in random.sample(real_donors, random.randint(8, 40)):
        ts = start + timedelta(days=random.uniform(0, 30))
        amt = random.uniform(2, 7) if random.random() < big_p else donation_amount()
        add_tx(ts, d, creator, amt, cid, "donate", "scammer", 1)


# Xáo trộn thứ tự để mã chiến dịch (C001...) không lộ loại
plan = ["clean"] * N_CLEAN + ["wash_trading"] * N_WASH + ["scammer"] * N_SCAM
random.shuffle(plan)
for i, kind in enumerate(plan, start=1):
    cid = f"C{i:03d}"
    {"clean": make_clean, "wash_trading": make_wash, "scammer": make_scammer}[kind](cid)

# ---------------------------------------------------------------
# Xuất file
# ---------------------------------------------------------------
tx_df = pd.DataFrame(transactions).sort_values("timestamp").reset_index(drop=True)
tx_df["tx_id"] = [f"TX{i + 1:05d}" for i in range(len(tx_df))]
camp_df = pd.DataFrame(campaigns).sort_values("campaign_id").reset_index(drop=True)
pd.DataFrame({"wallet": blacklist}).to_csv("blacklist.csv", index=False)
tx_df.to_csv("transactions.csv", index=False)
camp_df.to_csv("campaigns.csv", index=False)

print(f"Số chiến dịch : {len(camp_df)}")
print(f"Số giao dịch  : {len(tx_df)}")
print("\nChiến dịch theo kịch bản:")
print(camp_df.groupby("scenario").size())
print("\nGiao dịch theo kịch bản:")
print(tx_df.groupby("scenario").size())