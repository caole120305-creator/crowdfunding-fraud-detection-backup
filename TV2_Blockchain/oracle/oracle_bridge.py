"""CrowdTrust local oracle. Private key is read only from ORACLE_PRIVATE_KEY."""

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from web3 import Web3

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEPLOYMENT = ROOT / "artifacts_export" / "deployment.json"
DEFAULT_ABI = ROOT / "artifacts_export" / "Crowdfunding.abi.json"
MOCK_SCORES = {"C001": 10, "C002": 60, "C012": 90}
CID = re.compile(r"^C[0-9]{3,}$")
WALLET = re.compile(r"^0x[0-9a-fA-F]{8,40}$")


def parser():
    p = argparse.ArgumentParser(description="Sync API risk scores to Crowdfunding.sol")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--sync-list", help="Comma-separated campaign IDs, e.g. C001,C002")
    source.add_argument("--watch", action="store_true", help="Poll CampaignCreated/Donated events")
    p.add_argument("--mode", choices=("mock", "live"), required=True)
    p.add_argument("--api-url", default="http://127.0.0.1:8000")
    p.add_argument("--rpc-url", help="Overrides rpcUrl in deployment.json")
    p.add_argument("--deployment", type=Path, default=DEFAULT_DEPLOYMENT)
    p.add_argument("--abi", type=Path, default=DEFAULT_ABI)
    p.add_argument("--from-block", type=int, help="For --watch; default: next block")
    p.add_argument("--poll-seconds", type=float, default=1.0)
    return p


def connect(args):
    deployment = json.loads(args.deployment.read_text(encoding="utf-8"))
    abi = json.loads(args.abi.read_text(encoding="utf-8"))
    w3 = Web3(Web3.HTTPProvider(args.rpc_url or deployment["rpcUrl"], request_kwargs={"timeout": 15}))
    if not w3.is_connected():
        raise RuntimeError("Cannot connect to Hardhat RPC")
    if w3.eth.chain_id != deployment["chainId"]:
        raise RuntimeError("Chain ID differs from deployment.json; redeploy after a node reset")
    address = Web3.to_checksum_address(deployment["contractAddress"])
    if not w3.eth.get_code(address):
        raise RuntimeError("No contract code at deployment address; redeploy after a node reset")
    contract = w3.eth.contract(address=address, abi=abi)
    key = os.environ.get("ORACLE_PRIVATE_KEY")
    if not key:
        raise RuntimeError("Set ORACLE_PRIVATE_KEY to local account #1 private key")
    signer = w3.eth.account.from_key(key)
    if signer.address.lower() != deployment["oracle"].lower() or signer.address.lower() != contract.functions.oracle().call().lower():
        raise RuntimeError("ORACLE_PRIVATE_KEY does not match the deployed oracle")
    return w3, contract, signer


def validate_score(data, requested_id):
    if not isinstance(data, dict) or data.get("campaign_id") != requested_id:
        raise ValueError("RiskScore campaign_id mismatch")
    score = data.get("risk_score")
    if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
        raise ValueError("RiskScore risk_score must be an integer 0..100")
    if data.get("risk_level") not in ("LOW", "MEDIUM", "HIGH"):
        raise ValueError("RiskScore risk_level invalid")
    expected_level = "HIGH" if score > 80 else "MEDIUM" if score > 40 else "LOW"
    if data["risk_level"] != expected_level:
        raise ValueError("RiskScore risk_level disagrees with risk_score")
    wallets = data.get("suspicious_wallets")
    if not isinstance(wallets, list) or any(not isinstance(w, str) or not WALLET.fullmatch(w) for w in wallets):
        raise ValueError("RiskScore suspicious_wallets invalid")
    if not isinstance(data.get("computed_at"), str):
        raise ValueError("RiskScore computed_at missing")
    return data


def fetch_score(campaign_id, mode, api_url):
    if not CID.fullmatch(campaign_id):
        raise ValueError(f"Invalid campaign ID: {campaign_id}")
    if mode == "mock":
        if campaign_id not in MOCK_SCORES:
            raise ValueError(f"No mock score for {campaign_id}")
        score = MOCK_SCORES[campaign_id]
        level = "HIGH" if score > 80 else "MEDIUM" if score > 40 else "LOW"
        data = {
            "campaign_id": campaign_id,
            "risk_score": score,
            "risk_level": level,
            "suspicious_wallets": [],
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }
        return validate_score(data, campaign_id), None, None
    start = time.perf_counter()
    response = requests.post(
        api_url.rstrip("/") + "/predict",
        json={"campaign_id": campaign_id},
        timeout=15,
    )
    api_ms = (time.perf_counter() - start) * 1000
    response.raise_for_status()
    process_ms = response.headers.get("X-Process-Time-ms")
    return validate_score(response.json(), campaign_id), api_ms, float(process_ms) if process_ms else None


def sync_one(w3, contract, signer, campaign_id, mode, api_url):
    campaign = contract.functions.campaigns(campaign_id).call()
    if not campaign[12]:
        raise ValueError(f"Campaign {campaign_id} not deployed")
    if campaign[11] or campaign[8] == 3:
        print(f"SKIP {campaign_id}: withdrawn or permanently frozen")
        return None
    start = time.perf_counter()
    risk, api_ms, process_ms = fetch_score(campaign_id, mode, api_url)
    if campaign[9] and campaign[6] == risk["risk_score"] and campaign[7] == risk["risk_level"]:
        print(f"SKIP {campaign_id}: score already current")
        return None
    fn = contract.functions.updateRiskScore(
        campaign_id, risk["risk_score"], risk["risk_level"], risk["suspicious_wallets"]
    )
    gas_estimate = fn.estimate_gas({"from": signer.address})
    tx = fn.build_transaction({
        "from": signer.address,
        "chainId": w3.eth.chain_id,
        "nonce": w3.eth.get_transaction_count(signer.address, "pending"),
        "gas": gas_estimate * 12 // 10 + 10_000,
        "gasPrice": w3.eth.gas_price,
    })
    signed = signer.sign_transaction(tx)
    tx_start = time.perf_counter()
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
    tx_confirm_ms = (time.perf_counter() - tx_start) * 1000
    if receipt.status != 1:
        raise RuntimeError(f"Oracle transaction reverted: {Web3.to_hex(tx_hash)}")
    row = {
        "campaign_id": campaign_id,
        "mode": mode,
        "risk_score": risk["risk_score"],
        "api_ms": round(api_ms, 3) if api_ms is not None else None,
        "api_process_ms": process_ms,
        "tx_confirm_ms": round(tx_confirm_ms, 3),
        "total_oracle_ms": round((time.perf_counter() - start) * 1000, 3),
        "gas_used": receipt.gasUsed,
        "tx_hash": Web3.to_hex(tx_hash),
    }
    print(json.dumps(row, ensure_ascii=False))
    return row


def sync_list(w3, contract, signer, ids, mode, api_url):
    results = []
    for campaign_id in ids:
        result = sync_one(w3, contract, signer, campaign_id, mode, api_url)
        if result is not None:
            results.append(result)
    return results


def watch(w3, contract, signer, args):
    cursor = args.from_block if args.from_block is not None else w3.eth.block_number + 1
    pending = set()
    print(f"Watching from block {cursor}; Ctrl+C to stop")
    while True:
        latest = w3.eth.block_number
        if latest >= cursor:
            end = min(latest, cursor + 499)
            logs = w3.eth.get_logs({"fromBlock": cursor, "toBlock": end, "address": contract.address})
            for log in logs:
                for event in (contract.events.CampaignCreated(), contract.events.Donated()):
                    try:
                        decoded = event.process_log(log)
                    except Exception:
                        continue
                    pending.add(decoded["args"]["campaignId"])
                    break
            cursor = end + 1
        for campaign_id in sorted(pending):
            try:
                sync_one(w3, contract, signer, campaign_id, args.mode, args.api_url)
                pending.remove(campaign_id)
            except Exception as exc:
                print(f"RETRY {campaign_id}: {exc}")
        time.sleep(args.poll_seconds)


def main():
    args = parser().parse_args()
    w3, contract, signer = connect(args)
    if args.sync_list:
        ids = [x.strip() for x in args.sync_list.split(",") if x.strip()]
        if not ids:
            raise ValueError("--sync-list is empty")
        sync_list(w3, contract, signer, ids, args.mode, args.api_url)
    else:
        try:
            watch(w3, contract, signer, args)
        except KeyboardInterrupt:
            print("Oracle watch stopped")


if __name__ == "__main__":
    main()
