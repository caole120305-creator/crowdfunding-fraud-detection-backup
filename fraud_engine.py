"""
fraud_engine.py - "Bộ não" dùng chung của TV1 (thay cho phần tính đặc trưng trong graph_analysis.py)

Một chỗ duy nhất biết cách:
  1. biến giao dịch thô của 1 chiến dịch thành các con số (đặc trưng)
  2. tìm các ví nghi vấn (bằng thuật toán, KHÔNG dùng nhãn is_fraud)
  3. dựng dữ liệu đồ thị cho web (nút/cạnh)
  4. chấm điểm rủi ro 0-100 khi có mô hình

Dùng chung cho: train_model.py (huấn luyện), api.py (API), mô phỏng tấn công, Oracle.
Không chạy trực tiếp file này; các file khác import nó.
"""
from datetime import datetime

import networkx as nx
import pandas as pd

FREEZE_THRESHOLD = 80  # điểm > 80 thì Smart Contract khóa rút tiền
KYC_THRESHOLD = 50     # điểm > 50 thì yêu cầu KYC (chưa khóa tiền)


def action_for(score):
    """Chính sách hai mức: >80 khóa rút tiền, >50 yêu cầu KYC, còn lại bình thường."""
    if score > FREEZE_THRESHOLD:
        return "FREEZE"
    if score > KYC_THRESHOLD:
        return "KYC"
    return "OK"

# Tên các đặc trưng đưa vào mô hình (thứ tự cố định)
FEATURES = [
    "num_wallets", "num_donors", "tx_per_donor",
    "max_degree_centrality", "max_pagerank", "avg_clustering",
    "max_out_degree_non_creator", "max_cluster_size", "cluster_donate_ratio",
    "ratio_first_48h", "funded_donor_ratio", "from_blacklist",
    "avg_donation", "creator_prev_failed",
    "funded_amount_share", "creator_funded_share", "has_relay", "max_donor_share",
]


def risk_level(score):
    """Theo Data Dictionary: LOW 0-40, MEDIUM 41-80, HIGH 81-100."""
    if score > FREEZE_THRESHOLD:
        return "HIGH"
    return "MEDIUM" if score > 40 else "LOW"


def prepare_tx(tx):
    """Đảm bảo cột thời gian là kiểu datetime (an toàn khi gọi nhiều lần)."""
    tx = tx.copy()
    tx["timestamp"] = pd.to_datetime(tx["timestamp"])
    return tx


def build_graph(d):
    """Mỗi ví = 1 nút, mỗi cặp (gửi -> nhận) = 1 cạnh có hướng, cộng dồn tiền và số lần."""
    G = nx.DiGraph()
    agg = d.groupby(["from_wallet", "to_wallet"]).agg(
        weight=("amount_eth", "sum"), tx_count=("amount_eth", "size")).reset_index()
    for r in agg.itertuples(index=False):
        G.add_edge(r.from_wallet, r.to_wallet, weight=float(r.weight), tx_count=int(r.tx_count))
    return G


def find_suspects(creator, d, blacklist):
    """
    Tìm ví nghi vấn bằng thuật toán (không dùng nhãn):
      - ví đen        : ví trong blacklist có gửi tiền trong chiến dịch
      - ví con        : ví được chuyển tiền trong chiến dịch RỒI donate từ 2 lần trở lên
      - ví mẹ         : ví (không phải chủ dự án) cấp tiền cho từ 2 ví con trở lên
    Trả về (suspects, blacklisted).
    """
    donates = d[d.tx_type == "donate"]
    transfers = d[d.tx_type == "transfer"]

    blacklisted = set(d.from_wallet) & set(blacklist)

    funded = set(transfers.to_wallet) - {creator}
    donate_counts = donates.groupby("from_wallet").size()
    children = {w for w in funded if donate_counts.get(w, 0) >= 2}

    mothers = set()
    if children:
        sent = transfers[transfers.to_wallet.isin(children)].groupby("from_wallet").to_wallet.nunique()
        mothers = {w for w, n in sent.items() if n >= 2 and w != creator and w not in blacklisted}

    return (children | mothers) - blacklisted, blacklisted


def extract_features(campaign, d, blacklist):
    """
    campaign : dict có campaign_id, creator_wallet, start_time, creator_prev_failed
    d        : DataFrame giao dịch CỦA CHIẾN DỊCH ĐÓ (đã qua prepare_tx)
    Trả về dict đặc trưng.
    """
    creator = campaign["creator_wallet"]
    start = pd.Timestamp(campaign["start_time"])
    donates = d[d.tx_type == "donate"]
    transfers = d[d.tx_type == "transfer"]

    G = build_graph(d)
    n_nodes = G.number_of_nodes()
    deg = nx.degree_centrality(G) if n_nodes else {}
    pr = nx.pagerank(G) if n_nodes else {}
    clus = nx.average_clustering(G.to_undirected()) if n_nodes else 0

    # Ví (không phải chủ) gửi tiền cho nhiều ví khác nhất -> dấu hiệu "ví mẹ"
    max_out = max((G.out_degree(n) for n in G if n != creator), default=0)

    # Cụm ví: bỏ chủ dự án rồi xem các ví còn nối với nhau (xem giải thích trong chat)
    H = G.to_undirected()
    if creator in H:
        H.remove_node(creator)
    clusters = [c for c in nx.connected_components(H) if len(c) >= 3]
    max_cluster = max((len(c) for c in clusters), default=0)
    cluster_wallets = set().union(*clusters) if clusters else set()

    n_donors = donates.from_wallet.nunique()
    has_don = len(donates) > 0
    funded = set(transfers.to_wallet)
    total_amt = donates.amount_eth.sum() if has_don else 0
    creator_funded = set(transfers[transfers.from_wallet == creator].to_wallet)
    relay = (set(transfers.from_wallet) & funded) - {creator}
    new_feats = {
        "funded_amount_share": round(donates[donates.from_wallet.isin(funded)].amount_eth.sum() / total_amt, 3) if total_amt else 0,
        "creator_funded_share": round(donates[donates.from_wallet.isin(creator_funded)].amount_eth.sum() / total_amt, 3) if total_amt else 0,
        "has_relay": int(len(relay) > 0),
        "max_donor_share": round(donates.groupby("from_wallet").amount_eth.sum().max() / total_amt, 3) if total_amt else 0,
    }

    return {**new_feats,
        "num_wallets": n_nodes,
        "num_donors": n_donors,
        "tx_per_donor": round(len(donates) / max(n_donors, 1), 2),
        "max_degree_centrality": round(max(deg.values(), default=0), 3),
        "max_pagerank": round(max(pr.values(), default=0), 3),
        "avg_clustering": round(clus, 3),
        "max_out_degree_non_creator": max_out,
        "max_cluster_size": max_cluster,
        "cluster_donate_ratio": round(donates.from_wallet.isin(cluster_wallets).mean(), 3) if has_don else 0,
        "ratio_first_48h": round((donates.timestamp <= start + pd.Timedelta(hours=48)).mean(), 3) if has_don else 0,
        "funded_donor_ratio": round(donates.from_wallet.isin(funded).mean(), 3) if has_don else 0,
        "from_blacklist": int(transfers.from_wallet.isin(blacklist).any()),
        "avg_donation": round(donates.amount_eth.mean(), 3) if has_don else 0,
        "creator_prev_failed": int(campaign["creator_prev_failed"]),
    }


def short(w):
    return w[:6] + "..." if len(w) > 10 else w


def build_graph_json(campaign, d, suspects, blacklisted):
    """Dữ liệu cho web (Vis.js), đúng mục 5 của Data Dictionary."""
    creator = campaign["creator_wallet"]
    G = build_graph(d)
    nodes = []
    for w in G.nodes:
        if w == creator:
            group = "creator"
        elif w in blacklisted:
            group = "blacklisted"
        elif w in suspects:
            group = "suspect"
        else:
            group = "donor"
        nodes.append({"id": w, "label": short(w), "group": group})
    edges = [{"from": u, "to": v, "amount_eth": round(a["weight"], 4), "tx_count": a["tx_count"]}
             for u, v, a in G.edges(data=True)]
    return {"campaign_id": campaign["campaign_id"], "nodes": nodes, "edges": edges}


def analyze(campaign, tx, blacklist, bundle=None):
    """
    Hàm chính: nhận chiến dịch + giao dịch -> trả kết quả đầy đủ.
    bundle: {"model": ..., "features": [...]} đọc từ model.joblib (không có thì chưa chấm điểm).
    """
    tx = prepare_tx(tx)
    d = tx[tx.campaign_id == campaign["campaign_id"]]
    feats = extract_features(campaign, d, blacklist)
    suspects, blacklisted = find_suspects(campaign["creator_wallet"], d, blacklist)

    result = {
        "campaign_id": campaign["campaign_id"],
        "suspicious_wallets": sorted(suspects | blacklisted),
        "computed_at": datetime.now().isoformat(timespec="seconds"),
        "features": feats,
        "graph": build_graph_json(campaign, d, suspects, blacklisted),
    }
    if bundle is not None:
        x = pd.DataFrame([feats])[bundle["features"]]
        score = int(round(bundle["model"].predict_proba(x)[0, 1] * 100))
        result["risk_score"] = score
        result["risk_level"] = risk_level(score)
    return result