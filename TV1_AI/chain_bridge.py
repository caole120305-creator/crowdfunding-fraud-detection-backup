"""Local-only demo bridge from TV1 FastAPI to TV2's actual oracle and contract.

Only the original /predict score is committed to chain. The synthetic Sybil
transactions returned by /simulate/sybil remain in memory, not on chain.
"""
from __future__ import annotations

import importlib.util
import os
import threading
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

_STATUS = ("UNSCORED", "NORMAL", "KYC_REQUIRED", "FROZEN")
_LOCK = threading.Lock()


def _load_oracle(root: Path):
    path = root / "oracle" / "oracle_bridge.py"
    if not path.is_file():
        raise RuntimeError(f"Khong tim thay file Oracle TV2: {path}")
    spec = importlib.util.spec_from_file_location("crowdtrust_local_oracle_bridge", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Khong the nap oracle_bridge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _receipt(w3, signer, fn):
    gas_estimate = fn.estimate_gas({"from": signer.address})
    tx = fn.build_transaction({
        "from": signer.address,
        "chainId": w3.eth.chain_id,
        "nonce": w3.eth.get_transaction_count(signer.address, "pending"),
        "gas": gas_estimate * 12 // 10 + 10_000,
        "gasPrice": w3.eth.gas_price,
    })
    signed = signer.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
    if receipt.status != 1:
        raise RuntimeError("Giao dich tao campaign that bai")
    return w3.to_hex(tx_hash)


def sync_campaign(campaign_id: str, goal_eth):
    """Register (if missing), then commit the LIVE /predict score using TV2 Oracle.

    The sender of a newly registered campaign is the local demo Oracle account;
    it is NOT the campaign's historical dataset creator_wallet.
    """
    root = Path(os.environ.get(
        "CROWDTRUST_TV2_ROOT", r"D:\crowdtrust-blockchain\crowdtrust-blockchain"
    ))
    deployment_file = root / "artifacts_export" / "deployment.json"
    abi_file = root / "artifacts_export" / "Crowdfunding.abi.json"
    if not deployment_file.is_file() or not abi_file.is_file():
        raise RuntimeError("Thieu deployment.json hoac Crowdfunding.abi.json cua TV2")

    # Never send a local demo test account's private key to a public chain.
    import json
    deployment = json.loads(deployment_file.read_text(encoding="utf-8"))
    rpc_url = deployment.get("rpcUrl", "")
    host = urlparse(rpc_url).hostname
    if host not in ("127.0.0.1", "localhost", "::1") or deployment.get("chainId") != 31337:
        raise RuntimeError("Chi ho tro Hardhat local chain (31337, localhost)")

    oracle = _load_oracle(root)
    from argparse import Namespace
    args = Namespace(deployment=deployment_file, abi=abi_file, rpc_url=None)
    with _LOCK:
        w3, contract, signer = oracle.connect(args)
        current = contract.functions.campaigns(campaign_id).call()
        create_hash = None
        if not current[12]:  # exists at struct index 12
            try:
                goal_wei = int(Decimal(str(goal_eth)) * (10 ** 18))
            except (ValueError, TypeError, InvalidOperation) as exc:
                raise RuntimeError("goal_eth khong hop le") from exc
            if goal_wei <= 0:
                raise RuntimeError("goal_eth phai > 0")
            # createCampaign is public, so the Oracle's local demo account can create.
            # This address is the on-chain creator, not the creator from training data.
            create_hash = _receipt(
                w3, signer,
                contract.functions.createCampaign(campaign_id, goal_wei, 86400),
            )
            current = contract.functions.campaigns(campaign_id).call()
            if not current[12]:
                raise RuntimeError("Campaign tao xong nhung doc lai khong thay")

        oracle_row = None
        skip_reason = None
        if current[11]:
            skip_reason = "withdrawn"
        elif current[8] == 3:
            skip_reason = "previously_frozen"
        else:
            # Reuse TV2's already proven LIVE oracle logic; it calls TV1 /predict.
            oracle_row = oracle.sync_one(
                w3, contract, signer, campaign_id, "live", "http://127.0.0.1:8000"
            )
            if oracle_row is None:
                skip_reason = "already_current"

        result = contract.functions.campaigns(campaign_id).call()
        status_idx = int(result[8])
        if status_idx not in range(len(_STATUS)):
            raise RuntimeError("Contract tra ve trang thai khong hop le")
        onchain_score = int(result[6]) if result[9] else None
        if oracle_row is not None and (
            not result[9] or onchain_score != oracle_row["risk_score"]
        ):
            raise RuntimeError("Diem Oracle va diem doc lai tren chain khong khop")

        return {
            "campaign_id": campaign_id,
            "contract_address": contract.address,
            "chain_id": w3.eth.chain_id,
            "rpc_url": rpc_url,
            "created_on_chain": create_hash is not None,
            "create_tx_hash": create_hash,
            "oracle_tx_hash": oracle_row["tx_hash"] if oracle_row else None,
            "oracle_gas_used": oracle_row["gas_used"] if oracle_row else None,
            "skip_reason": skip_reason,
            "is_scored": bool(result[9]),
            "risk_score": onchain_score,
            "risk_level": result[7] if result[9] else None,
            "status": _STATUS[status_idx],
            "is_frozen": status_idx == 3,
            "withdrawn": bool(result[11]),
            "onchain_creator": result[1],
            "score_source": "TV1 /predict on original dataset (NOT /simulate/sybil)",
            "network": "Hardhat localhost (demo only)",
        }
