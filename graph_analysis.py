"""
T2.1 - Dựng đồ thị ví bằng NetworkX, tính chỉ số, vẽ hình
Cần: pandas, networkx, matplotlib
Chạy:  venv\\Scripts\\python.exe graph_analysis.py
Đầu vào : transactions.csv, campaigns.csv, blacklist.csv  (cùng thư mục)
Đầu ra  : campaign_features.csv  (bảng chỉ số, dùng cho T3.1 huấn luyện ML)
          graph_clean.png, graph_wash.png, graph_scammer.png  (hình đồ thị)
"""
import matplotlib
matplotlib.use("Agg")  # vẽ ra file ảnh, không cần mở cửa sổ
import matplotlib.pyplot as plt
import networkx as nx
import pandas as pd

tx = pd.read_csv("transactions.csv", parse_dates=["timestamp"])
camps = pd.read_csv("campaigns.csv", parse_dates=["start_time", "end_time"])
blacklist = set(pd.read_csv("blacklist.csv")["wallet"])


def build_graph(df):
    """Mỗi ví = 1 nút. Mỗi giao dịch = 1 cạnh có hướng (người gửi -> người nhận)."""
    G = nx.DiGraph()
    for _, r in df.iterrows():
        if G.has_edge(r.from_wallet, r.to_wallet):
            G[r.from_wallet][r.to_wallet]["weight"] += r.amount_eth   # cộng dồn nếu gửi nhiều lần
        else:
            G.add_edge(r.from_wallet, r.to_wallet, weight=r.amount_eth)
    return G


rows = []
graphs = {}
for _, c in camps.iterrows():
    d = tx[tx.campaign_id == c.campaign_id]
    G = build_graph(d)
    graphs[c.campaign_id] = G

    donates = d[d.tx_type == "donate"]
    transfers = d[d.tx_type == "transfer"]

    # --- Chỉ số đồ thị ---
    deg = nx.degree_centrality(G)          # ví nối với nhiều ví khác -> điểm cao
    pr = nx.pagerank(G)                    # ví "quan trọng" trong mạng lưới
    clus = nx.average_clustering(G.to_undirected())   # các ví hàng xóm có nối nhau không
    # Ví gửi tiền đi cho nhiều ví khác (không tính người tạo) -> dấu hiệu "ví mẹ"
    max_out = max((G.out_degree(n) for n in G if n != c.creator_wallet), default=0)

    # --- Phát hiện cụm ví (community detection) ---
    # Bỏ chủ dự án ra khỏi đồ thị: ai cũng nối với chủ dự án nên nếu giữ lại thì mọi ví dính thành 1 cục.
    # Sau khi bỏ, các ví vẫn nối với nhau (ví mẹ - ví con) sẽ tạo thành một "cụm" riêng.
    H = G.to_undirected()
    if c.creator_wallet in H:
        H.remove_node(c.creator_wallet)
    clusters = [cl for cl in nx.connected_components(H) if len(cl) >= 3]   # cụm từ 3 ví trở lên
    max_cluster = max((len(cl) for cl in clusters), default=0)             # cụm lớn nhất có bao nhiêu ví
    cluster_wallets = set().union(*clusters) if clusters else set()
    # Tỉ lệ giao dịch donate đến từ các ví nằm trong cụm đáng ngờ
    cluster_donate_ratio = donates.from_wallet.isin(cluster_wallets).mean() if len(donates) else 0

    # --- Chỉ số hành vi ---
    n_donors = donates.from_wallet.nunique()
    tx_per_donor = len(donates) / max(n_donors, 1)          # 1 ví donate lặp lại bao nhiêu lần
    # Tỉ lệ donate dồn trong 48h đầu
    first48 = (donates.timestamp <= c.start_time + pd.Timedelta(hours=48)).mean() if len(donates) else 0
    # Tỉ lệ ví donate mà chính nó vừa NHẬN tiền chuyển trong chiến dịch (ví con!)
    funded = set(transfers.to_wallet)
    funded_ratio = donates.from_wallet.isin(funded).mean() if len(donates) else 0
    # Nhận tiền từ ví trong blacklist
    from_blacklist = int(transfers.from_wallet.isin(blacklist).any())

    rows.append({
        "campaign_id": c.campaign_id,
        "num_wallets": G.number_of_nodes(),
        "num_donors": n_donors,
        "tx_per_donor": round(tx_per_donor, 2),
        "max_degree_centrality": round(max(deg.values()), 3),
        "max_pagerank": round(max(pr.values()), 3),
        "avg_clustering": round(clus, 3),
        "max_out_degree_non_creator": max_out,
        "max_cluster_size": max_cluster,
        "cluster_donate_ratio": round(cluster_donate_ratio, 3),
        "ratio_first_48h": round(first48, 3),
        "funded_donor_ratio": round(funded_ratio, 3),
        "from_blacklist": from_blacklist,
        "avg_donation": round(donates.amount_eth.mean(), 3),
        "creator_prev_failed": c.creator_prev_failed,
        "scenario": c.scenario,
        "is_fraud": c.is_fraud,
    })

feat = pd.DataFrame(rows)
feat.to_csv("campaign_features.csv", index=False)
print(feat.drop(columns=["campaign_id"]).groupby("scenario").mean(numeric_only=True).round(2).T)


# ---------------- Vẽ hình ----------------
def draw(cid, title, filename):
    G = graphs[cid]
    creator = camps.loc[camps.campaign_id == cid, "creator_wallet"].iloc[0]
    d = tx[tx.campaign_id == cid]
    funded = set(d[d.tx_type == "transfer"].to_wallet)
    senders_transfer = set(d[d.tx_type == "transfer"].from_wallet)
    colors, sizes = [], []
    for n in G.nodes:
        if n == creator:
            colors.append("gold"); sizes.append(500)           # chủ dự án
        elif n in blacklist:
            colors.append("black"); sizes.append(300)          # ví blacklist
        elif n in senders_transfer:
            colors.append("darkred"); sizes.append(400)        # ví mẹ
        elif n in funded:
            colors.append("red"); sizes.append(200)            # ví con
        else:
            colors.append("#4a90d9"); sizes.append(60)         # người donate thường
    plt.figure(figsize=(8, 8))
    pos = nx.spring_layout(G, seed=1, k=0.5)
    nx.draw_networkx_edges(G, pos, alpha=0.3, arrows=False)
    nx.draw_networkx_nodes(G, pos, node_color=colors, node_size=sizes)
    plt.title(title + "\nvàng = chủ dự án | xanh = donor thường | đỏ = ví con | đỏ đậm = ví mẹ | đen = blacklist",
              fontsize=9)
    plt.axis("off")
    plt.savefig(filename, dpi=120, bbox_inches="tight")
    plt.close()


first = lambda s: camps[camps.scenario == s].campaign_id.iloc[0]
draw(first("clean"), "Chiến dịch SẠCH", "graph_clean.png")
draw(first("wash_trading"), "Chiến dịch WASH TRADING", "graph_wash.png")
draw(first("scammer"), "Chiến dịch SCAMMER", "graph_scammer.png")
print("\nĐã tạo: campaign_features.csv, graph_clean.png, graph_wash.png, graph_scammer.png")