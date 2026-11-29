"""CrowdTrust local hybrid experiment: chain Donated events + original CSV + TV1 RF.

Read-only by default. Optional explicit on-chain commit is disabled by default.
The chain donations are real Hardhat test-ETH events, but existing CSV is synthetic.
The donor's recipient is mapped to the CSV creator for compatible feature extraction.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import threading
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

_WRITE_LOCK = threading.Lock()
_STATUSES = ("UNSCORED", "NORMAL", "KYC_REQUIRED", "FROZEN")
_TV2_DEFAULT = Path(r"D:\crowdtrust-blockchain\crowdtrust-blockchain")


def _tv2_root() -> Path:
    return Path(os.environ.get("CROWDTRUST_TV2_ROOT", str(_TV2_DEFAULT)))


def _connect(read_only=True):
    from web3 import Web3

    root = _tv2_root()
    dep_path = root / "artifacts_export" / "deployment.json"
    abi_path = root / "artifacts_export" / "Crowdfunding.abi.json"
    if not dep_path.is_file() or not abi_path.is_file():
        raise RuntimeError("TV2 export files not found; do not redeploy or edit addresses")
    deployment = json.loads(dep_path.read_text(encoding="utf-8"))
    rpc_url = str(deployment.get("rpcUrl", ""))
    parsed = urlparse(rpc_url)
    if (parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1")
            or int(deployment.get("chainId", 0)) != 31337):
        raise RuntimeError("This demo only supports HTTP localhost Hardhat chain 31337")
    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
    if not w3.is_connected() or int(w3.eth.chain_id) != 31337:
        raise RuntimeError("Hardhat is disconnected or has the wrong chain ID")
    address = Web3.to_checksum_address(deployment["contractAddress"])
    if not w3.eth.get_code(address):
        raise RuntimeError("Contract not found at exported address; do not redeploy")
    abi = json.loads(abi_path.read_text(encoding="utf-8"))
    contract = w3.eth.contract(address=address, abi=abi)
    return w3, contract, deployment, dep_path, abi_path


def _read_chain(w3, contract, campaign_id):
    c = contract.functions.campaigns(campaign_id).call()
    if not c[12]:
        raise ValueError(f"{campaign_id} does not exist on the current blockchain")
    status = int(c[8])
    if status < 0 or status >= len(_STATUSES):
        raise RuntimeError("Unexpected contract status")
    logs = contract.events.Donated().get_logs(from_block=0, to_block="latest")
    records = []
    seen = set()
    # Every record is a verified event emitted by this Crowdfunding contract.
    for ev in logs:
        data = ev["args"]
        if data["campaignId"] != campaign_id:
            continue
        hash_ = w3.to_hex(ev["transactionHash"])
        key = (hash_, int(ev["logIndex"]))
        if key in seen:
            continue
        seen.add(key)
        block = w3.eth.get_block(int(ev["blockNumber"]))
        records.append({
            "donor": str(data["donor"]),
            "amount_eth": float(w3.from_wei(int(data["amountWei"]), "ether")),
            "tx_hash": hash_,
            "log_index": int(ev["logIndex"]),
            "block_number": int(ev["blockNumber"]),
            "timestamp": datetime.fromtimestamp(int(block.timestamp), tz=timezone.utc),
        })
    records.sort(key=lambda r: (r["block_number"], r["log_index"]))
    if len(records) > 500:
        raise RuntimeError("Too many donation events for this local pilot (limit 500)")
    chain = {
        "status": _STATUSES[status],
        "risk_score": int(c[6]) if c[9] else None,
        "risk_level": str(c[7]) if c[9] else None,
        "is_scored": bool(c[9]),
        "withdrawn": bool(c[11]),
        "escrow_eth": str(w3.from_wei(int(c[4]), "ether")),
        "creator_wallet": str(c[1]),
        "contract_address": contract.address,
        "chain_id": int(w3.eth.chain_id),
    }
    return records, chain


def _summarize(r):
    return {
        "risk_score": int(r["risk_score"]),
        "risk_level": str(r["risk_level"]),
        "suspicious_wallets": [str(w) for w in r["suspicious_wallets"]],
    }


def _analyze(campaign_id, records, state, tv1_root, onchain_creator):
    import pandas as pd
    import fraud_engine as fe

    camp = state["camps"].get(campaign_id)
    if camp is None:
        raise ValueError(f"{campaign_id} is not in the TV1 CSV dataset")
    # Use the existing in-memory original baseline, exactly as /predict does.
    original_tx = state["tx"]
    before_rows = original_tx[original_tx.campaign_id == campaign_id]
    before = _summarize(fe.analyze(camp, before_rows, state["blacklist"], state["bundle"]))

    csv_creator = str(camp["creator_wallet"])
    warnings = []
    if csv_creator.lower() != onchain_creator.lower():
        warnings.append("CSV creator wallet differs from chain creator; recipient is mapped to the CSV creator for this pilot")
    if records:
        raw = pd.read_csv(tv1_root / "transactions.csv")
        additions = [{
            "campaign_id": campaign_id,
            "timestamp": d["timestamp"].strftime("%Y-%m-%d %H:%M:%S.%f"),
            "from_wallet": d["donor"],
            "to_wallet": csv_creator,
            "amount_eth": d["amount_eth"],
            "tx_type": "donate",
        } for d in records]
        updated_raw = pd.concat([raw, pd.DataFrame(additions)], ignore_index=True)
        prepared = fe.prepare_tx(updated_raw)
        prepared_for_campaign = prepared[prepared.campaign_id == campaign_id]
        after = _summarize(fe.analyze(camp, prepared_for_campaign, state["blacklist"], state["bundle"]))
        latest_csv = pd.to_datetime(before_rows["timestamp"], utc=True, errors="coerce").max()
        if pd.notna(latest_csv) and any(
            abs(pd.Timestamp(d["timestamp"]) - latest_csv) > pd.Timedelta(days=1)
            for d in records
        ):
            warnings.append("On-chain and CSV timestamps differ by more than 1 day; this is not a validity or accuracy evaluation")
        after_count = int(len(prepared_for_campaign))
    else:
        after = dict(before)
        after_count = int(len(before_rows))
    warnings.append("Hybrid input = synthetic CSV plus confirmed Hardhat donations; not chain-only AI")
    return before, after, int(len(before_rows)), after_count, warnings


def _fingerprint(campaign_id, records):
    rows = [f"{x['tx_hash']}:{x['log_index']}:{x['amount_eth']}" for x in records]
    return hashlib.sha256((campaign_id + "|" + "|".join(rows)).encode("utf-8")).hexdigest()


def preview(campaign_id, state, tv1_root):
    if not __import__("re").fullmatch(r"C[0-9]{3,}", campaign_id):
        raise ValueError("Invalid campaign ID: expected C001 format")
    w3, contract, _, _, _ = _connect()
    events, chain = _read_chain(w3, contract, campaign_id)
    before, after, count_before, count_after, warnings = _analyze(
        campaign_id, events, state, Path(tv1_root), chain["creator_wallet"]
    )
    output_events = [{
        "tx_hash": e["tx_hash"], "donor": e["donor"],
        "amount_eth": e["amount_eth"], "block_number": e["block_number"],
        "timestamp_utc": e["timestamp"].isoformat(),
    } for e in events]
    can_update = bool(events) and not chain["withdrawn"] and chain["status"] != "FROZEN" and (
        not chain["is_scored"] or chain["risk_score"] != after["risk_score"] or chain["risk_level"] != after["risk_level"]
    )
    return {
        "campaign_id": campaign_id, "mode": "HYBRID_READ_ONLY_PREVIEW",
        "before": before, "after": after, "csv_transactions": count_before,
        "hybrid_transactions": count_after, "new_chain_donations": len(events),
        "fingerprint": _fingerprint(campaign_id, events),
        "donations": output_events[-30:], "chain": chain,
        "warnings": warnings, "score_changed_by_donation": before["risk_score"] != after["risk_score"],
        "onchain_needs_update": can_update,
        "write_enabled": os.environ.get("CROWDTRUST_HYBRID_WRITE") == "YES",
        "note": "Preview only. No transaction, CSV edit, model edit, or Oracle update.",
    }


def commit(campaign_id, fingerprint, expected_score, confirmed, acknowledge_limitations, state, tv1_root):
    """Explicit, guarded Oracle update of the HYBRID score, never original /predict."""
    if os.environ.get("CROWDTRUST_HYBRID_WRITE") != "YES":
        raise PermissionError("Hybrid writes disabled. Set CROWDTRUST_HYBRID_WRITE=YES only for a local test")
    if not confirmed or not acknowledge_limitations:
        raise PermissionError("Confirm irreversible status risk and limitations explicitly")
    with _WRITE_LOCK:
        current = preview(campaign_id, state, tv1_root)
        if current["fingerprint"] != fingerprint or current["after"]["risk_score"] != expected_score:
            raise ValueError("Chain donations or model score changed; refresh preview and confirm again")
        if not current["new_chain_donations"]:
            raise ValueError("No verified Hardhat donations; refusing to score")
        if current["chain"]["withdrawn"] or current["chain"]["status"] == "FROZEN":
            raise ValueError("Campaign is withdrawn or FROZEN; cannot rescore")
        if not current["onchain_needs_update"]:
            return {"skip_reason": "already_current", "tx_hash": None, "preview": current}

        # Reuse TV2's validation and signer/address checks; do NOT invoke
        # sync_one, since that function reads the original /predict score.
        root = _tv2_root()
        oracle_path = root / "oracle" / "oracle_bridge.py"
        spec = importlib.util.spec_from_file_location("hybrid_local_oracle_bridge", oracle_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("TV2 oracle_bridge.py not found")
        oracle = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(oracle)
        dep = root / "artifacts_export" / "deployment.json"
        abi = root / "artifacts_export" / "Crowdfunding.abi.json"
        w3, contract, signer = oracle.connect(Namespace(deployment=dep, abi=abi, rpc_url=None))
        # Check donor-event fingerprint and score a second time after signer connect.
        reread = preview(campaign_id, state, tv1_root)
        if reread["fingerprint"] != fingerprint or reread["after"] != current["after"]:
            raise ValueError("Chain state changed while preparing transaction")
        score_info = {
            "campaign_id": campaign_id,
            "risk_score": int(current["after"]["risk_score"]),
            "risk_level": str(current["after"]["risk_level"]),
            "suspicious_wallets": current["after"]["suspicious_wallets"],
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }
        oracle.validate_score(score_info, campaign_id)
        fn = contract.functions.updateRiskScore(
            campaign_id, score_info["risk_score"], score_info["risk_level"], score_info["suspicious_wallets"]
        )
        gas = fn.estimate_gas({"from": signer.address})
        tx = fn.build_transaction({
            "from": signer.address, "chainId": int(w3.eth.chain_id),
            "nonce": w3.eth.get_transaction_count(signer.address, "pending"),
            "gas": gas * 12 // 10 + 10_000, "gasPrice": w3.eth.gas_price,
        })
        signed = signer.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        if int(receipt.status) != 1:
            raise RuntimeError("Oracle update reverted: " + w3.to_hex(tx_hash))
        new_chain = contract.functions.campaigns(campaign_id).call()
        if int(new_chain[6]) != score_info["risk_score"] or not new_chain[9]:
            raise RuntimeError("Oracle receipt successful but on-chain score mismatch")
        return {
            "skip_reason": None, "tx_hash": w3.to_hex(tx_hash),
            "block_number": int(receipt.blockNumber),
            "onchain_score": int(new_chain[6]),
            "onchain_status": _STATUSES[int(new_chain[8])],
            "source": "Hybrid synthetic CSV + verified Hardhat Donated events, NOT chain-only",
        }
