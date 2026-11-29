"""Local-only cashflow check with real TV1 /predict scores and Hardhat test ETH."""

import csv
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "oracle"))
from oracle_bridge import connect, sync_one  # noqa: E402

from argparse import Namespace

DEPLOYMENT = ROOT / "artifacts_export" / "deployment.json"
ABI = ROOT / "artifacts_export" / "Crowdfunding.abi.json"
API_URL = os.environ.get("CROWDTRUST_API_URL", "http://127.0.0.1:8000")
CASES = [("C005", "NORMAL", 1), ("C179", "KYC_REQUIRED", 2), ("C019", "FROZEN", 3)]


def receipt(w3, tx_hash):
    result = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
    if result.status != 1:
        raise RuntimeError(f"Transaction failed: {w3.to_hex(tx_hash)}")
    return {"tx_hash": w3.to_hex(tx_hash), "gas_used": result.gasUsed}


def main():
    w3, contract, signer = connect(Namespace(deployment=DEPLOYMENT, abi=ABI, rpc_url=None))
    if w3.eth.chain_id != 31337:
        raise RuntimeError("This script only runs on local Hardhat chain 31337")
    accounts = w3.eth.accounts
    owner, oracle_address, creator, donor_a, donor_b = accounts[:5]
    if oracle_address.lower() != signer.address.lower():
        raise RuntimeError("Hardhat account #1 is not the configured oracle")

    with (ROOT.parent / "TV1_AI" / "campaigns.csv").open(encoding="utf-8-sig", newline="") as handle:
        camps = {row["campaign_id"]: row for row in csv.DictReader(handle)}
    with (ROOT.parent / "TV1_AI" / "eval_predictions.csv").open(encoding="utf-8-sig", newline="") as handle:
        cv = {row["campaign_id"]: row for row in csv.DictReader(handle)}

    results = []
    for campaign_id, expected_status, status_code in CASES:
        if contract.functions.campaigns(campaign_id).call()[12]:
            raise RuntimeError(f"{campaign_id} already exists; start on a new local deployment")
        goal_wei = int(Decimal(camps[campaign_id]["goal_eth"]) * 10**18)
        create = receipt(
            w3,
            contract.functions.createCampaign(campaign_id, goal_wei, 3600).transact({"from": creator}),
        )
        amounts = [goal_wei // 2, goal_wei - goal_wei // 2]
        donations = [
            receipt(w3, contract.functions.donate(campaign_id).transact({"from": donor, "value": amount}))
            for donor, amount in zip((donor_a, donor_b), amounts)
        ]
        oracle_row = sync_one(w3, contract, signer, campaign_id, "live", API_URL)
        current = contract.functions.campaigns(campaign_id).call()
        if current[8] != status_code or current[4] != goal_wei:
            raise RuntimeError(f"{campaign_id} status or escrow mismatch")
        result = {
            "campaign_id": campaign_id,
            "scenario": cv[campaign_id]["scenario"],
            "cv_score": int(cv[campaign_id]["risk_score"]),
            "api_score": oracle_row["risk_score"],
            "status": expected_status,
            "goal_wei": goal_wei,
            "create": create,
            "donations": donations,
            "oracle": oracle_row,
        }
        event_name = "KYCRequired" if status_code == 2 else "ScamAlert" if status_code == 3 else None
        if event_name:
            event = getattr(contract.events, event_name)()
            logs = event.process_receipt(w3.eth.get_transaction_receipt(oracle_row["tx_hash"]))
            if len(logs) != 1:
                raise RuntimeError(f"Missing {event_name} for {campaign_id}")
            result["risk_event"] = event_name
        results.append(result)

    # Hardhat-only time travel; all campaigns have completed before settlement.
    latest_deadline = max(contract.functions.campaigns(cid).call()[5] for cid, _, _ in CASES)
    response = w3.provider.make_request("evm_setNextBlockTimestamp", [latest_deadline])
    if "error" in response:
        raise RuntimeError(response["error"])
    response = w3.provider.make_request("evm_mine", [])
    if "error" in response:
        raise RuntimeError(response["error"])

    for result in results:
        campaign_id = result["campaign_id"]
        if result["status"] == "FROZEN":
            try:
                contract.functions.withdraw(campaign_id).call({"from": creator})
                raise RuntimeError("FROZEN withdrawal unexpectedly succeeded")
            except Exception as exc:
                if "Campaign frozen due to high risk" not in str(exc):
                    raise
            result["withdraw"] = "REVERT: Campaign frozen due to high risk"
            result["refunds"] = [
                receipt(w3, contract.functions.refund(campaign_id).transact({"from": donor}))
                for donor in (donor_a, donor_b)
            ]
            current = contract.functions.campaigns(campaign_id).call()
            if current[4] != 0 or current[11]:
                raise RuntimeError("FROZEN escrow did not fully refund")
            result["escrow_after_wei"] = current[4]
        else:
            result["withdraw"] = receipt(
                w3, contract.functions.withdraw(campaign_id).transact({"from": creator})
            )
            current = contract.functions.campaigns(campaign_id).call()
            if current[4] != 0 or not current[11]:
                raise RuntimeError("Withdrawal did not settle escrow")
            result["escrow_after_wei"] = current[4]
            if result["status"] == "KYC_REQUIRED" and current[10]:
                raise RuntimeError("KYC unexpectedly verified; experiment requires unverified KYC")

    target = ROOT / "reports" / "live_cashflow_results.json"
    target.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(results)} live-score cashflow cases: {target}")
    for item in results:
        print(item["campaign_id"], item["status"], "CV", item["cv_score"],
              "API", item["api_score"], "withdraw", item["withdraw"],
              "refunds", len(item.get("refunds", [])))


if __name__ == "__main__":
    main()
