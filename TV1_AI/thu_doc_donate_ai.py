"""READ-ONLY local experiment: Hardhat Donated event -> TV1 CSV -> existing model.

This is a HYBRID check: existing synthetic CSV + one verified real Hardhat
transaction. It does not show that the model can work from chain data alone.
No blockchain transactions are signed, sent or written.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_TX = "0xca4fdbb18c24a1d923abc767bfc102acd0f0dc2673350302b0755ea8d666db59"
DEFAULT_TV2 = Path(r"D:\crowdtrust-blockchain\crowdtrust-blockchain")


def stop(message):
    raise RuntimeError(message)


def read_verified_donation(root, campaign_id, tx_hash):
    try:
        from web3 import Web3
    except ImportError as exc:
        raise RuntimeError("Chua cai web3 cho venv TV1: python -m pip install web3") from exc

    export = root / "artifacts_export"
    deployment_path = export / "deployment.json"
    abi_path = export / "Crowdfunding.abi.json"
    if not deployment_path.is_file() or not abi_path.is_file():
        stop("Khong tim thay deployment.json / Crowdfunding.abi.json cua TV2.")

    dep = json.loads(deployment_path.read_text(encoding="utf-8"))
    rpc_url = dep.get("rpcUrl", "")
    host = urlparse(rpc_url).hostname
    if host not in ("127.0.0.1", "localhost", "::1") or int(dep.get("chainId", 0)) != 31337:
        stop("Chi cho phep doc Hardhat LOCAL: chainId 31337, RPC localhost.")
    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 15}))
    if not w3.is_connected():
        stop("Khong ket noi duoc Hardhat RPC. Kiem tra node, KHONG deploy lai.")
    if int(w3.eth.chain_id) != 31337:
        stop("Node khong phai Hardhat chainId 31337.")
    contract_address = Web3.to_checksum_address(dep["contractAddress"])
    if not w3.eth.get_code(contract_address):
        stop("Contract khong ton tai o dia chi export. Dung, KHONG deploy lai.")

    abi = json.loads(abi_path.read_text(encoding="utf-8"))
    contract = w3.eth.contract(address=contract_address, abi=abi)
    if len(tx_hash) != 66 or not tx_hash.startswith("0x"):
        stop("Tx hash phai co 0x + 64 ky tu hex.")
    try:
        tx = w3.eth.get_transaction(tx_hash)
        receipt = w3.eth.get_transaction_receipt(tx_hash)
    except Exception as exc:
        raise RuntimeError("Khong tim thay giao dich nay tren node hien tai (co the node da reset).") from exc
    if int(receipt.status) != 1:
        stop("Giao dich khong thanh cong (receipt.status != 1).")
    if not tx.to or tx.to.lower() != contract_address.lower():
        stop("Tx khong gui toi Crowdfunding contract dang dung.")

    found = []
    for log in receipt.logs:
        if log.address.lower() != contract_address.lower():
            continue
        try:
            ev = contract.events.Donated().process_log(log)
        except Exception:
            continue
        args = ev["args"]
        if args["campaignId"] == campaign_id:
            found.append({"donor": args["donor"],
                          "amount_wei": int(args["amountWei"]),
                          "block_number": int(receipt.blockNumber)})
    if len(found) != 1:
        stop(f"Can dung 1 su kien Donated cua {campaign_id} trong tx, thuc te co {len(found)}.")

    block = w3.eth.get_block(receipt.blockNumber)
    info = found[0]
    info["tx_hash"] = tx_hash
    info["timestamp"] = datetime.fromtimestamp(int(block.timestamp), tz=timezone.utc)
    info["amount_eth"] = float(w3.from_wei(info["amount_wei"], "ether"))
    info["contract_address"] = contract_address
    onchain = contract.functions.campaigns(campaign_id).call()
    if not bool(onchain[12]):
        stop("Campaign khong ton tai trong contract hien tai.")
    info["onchain_creator"] = onchain[1]
    info["onchain_escrow_eth"] = str(w3.from_wei(onchain[4], "ether"))
    return info


def analyze_hybrid(tv1_root, campaign_id, donation):
    try:
        import joblib
        import pandas as pd
        import fraud_engine as fe
    except ImportError as exc:
        raise RuntimeError("Thieu fraud_engine.py hoac thu vien TV1; chay trong venv TV1.") from exc

    for f in ("campaigns.csv", "transactions.csv", "blacklist.csv", "model.joblib"):
        if not (tv1_root / f).is_file():
            stop(f"Thieu {f} tai {tv1_root}.")

    camps = pd.read_csv(tv1_root / "campaigns.csv")
    matching = camps.loc[camps["campaign_id"] == campaign_id]
    if len(matching) != 1:
        stop(f"Can dung 1 dong {campaign_id} trong campaigns.csv, thay {len(matching)}.")
    camp = matching.iloc[0].to_dict()
    synthetic_creator = camp["creator_wallet"]
    raw_tx = pd.read_csv(tv1_root / "transactions.csv")
    required = {"campaign_id", "timestamp", "from_wallet", "to_wallet", "amount_eth", "tx_type"}
    if not required.issubset(raw_tx.columns):
        stop("transactions.csv thieu cot: " + ", ".join(sorted(required - set(raw_tx.columns))))

    blacklisted = set(pd.read_csv(tv1_root / "blacklist.csv")["wallet"])
    bundle = joblib.load(tv1_root / "model.joblib")
    original = fe.prepare_tx(raw_tx.copy())
    tx_before = original[original.campaign_id == campaign_id].copy()
    score_before = fe.analyze(camp, tx_before, blacklisted, bundle)

    # CSV represents donation edges as donor -> synthetic creator_wallet.
    # We map the on-chain Donated event's donor to that existing dataset target.
    # This *does not* mean the CSV creator wallet is the real on-chain creator.
    row = {
        "campaign_id": campaign_id,
        "timestamp": donation["timestamp"].strftime("%Y-%m-%d %H:%M:%S.%f"),
        "from_wallet": donation["donor"],
        "to_wallet": synthetic_creator,
        "amount_eth": donation["amount_eth"],
        "tx_type": "donate",
    }
    # Preserve optional CSV columns without inventing values.
    augmented = pd.concat([raw_tx, pd.DataFrame([row])], ignore_index=True)
    prepared = fe.prepare_tx(augmented)
    tx_after = prepared[prepared.campaign_id == campaign_id].copy()
    score_after = fe.analyze(camp, tx_after, blacklisted, bundle)

    latest_csv = pd.to_datetime(tx_before["timestamp"], utc=True, errors="coerce").max()
    time_warning = None
    if pd.notna(latest_csv) and donation["timestamp"] > latest_csv + pd.Timedelta(days=1):
        time_warning = ("Thoi diem giao dich Hardhat moi hon giao dich CSV gan nhat tren 1 ngay. "
                        "Day la du lieu GHEP khac thoi gian, khong dung lam danh gia do chinh xac.")
    return {
        "before": score_before, "after": score_after,
        "csv_transactions": len(tx_before), "hybrid_transactions": len(tx_after),
        "csv_creator": synthetic_creator, "time_warning": time_warning,
    }


def main():
    p = argparse.ArgumentParser(description="Thu doc giao dich Hardhat va cham lai AI TV1, KHONG ghi blockchain")
    p.add_argument("--campaign", default="C001")
    p.add_argument("--tx", default=DEFAULT_TX)
    p.add_argument("--tv1", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument("--tv2", type=Path, default=DEFAULT_TV2)
    args = p.parse_args()
    print("=== THU READ-ONLY - khong gui giao dich, khong deploy, khong sua CSV/model ===", flush=True)
    d = read_verified_donation(args.tv2, args.campaign, args.tx)
    print(f"ON-CHAIN OK: campaign={args.campaign}, block={d['block_number']}, ")
    print(f"  donor={d['donor']}, ETH_test={d['amount_eth']}, tx={d['tx_hash']}")
    print(f"  onchain_creator={d['onchain_creator']}, current_escrow={d['onchain_escrow_eth']} ETH_test")

    out = analyze_hybrid(args.tv1, args.campaign, d)
    a, b = out["before"], out["after"]
    print("\n=== SO SANH DIEM AI (chi dung de thu tich hop) ===")
    print(f"CSV goc: {out['csv_transactions']} giao dich, diem={a['risk_score']}, muc={a['risk_level']}")
    print(f"CSV + 1 Donated on-chain: {out['hybrid_transactions']} giao dich, "
          f"diem={b['risk_score']}, muc={b['risk_level']}")
    print(f"  Vi nghi van truoc/sau: {len(a.get('suspicious_wallets', []))} / {len(b.get('suspicious_wallets', []))}")
    print(f"  CHU Y: vi creator trong CSV = {out['csv_creator']}, "
          "KHAC vi tao campaign on-chain. Da map de tuong thich du lieu AI.")
    if out["time_warning"]:
        print("  CANH BAO:", out["time_warning"])
    print("\nKET LUAN: chi la mo hinh HYBRID CSV + 1 Donated duoc chung thuc on-chain.")
    print("Khong co giao dich nao duoc ghi len blockchain; khong sua diem Oracle.")
    if a['risk_score'] == b['risk_score']:
        print("Diem KHONG DOI sau 1 giao dich; dieu nay khong phai loi tu dong.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("LOI THU NGHIEM:", str(exc), file=sys.stderr)
        sys.exit(1)
