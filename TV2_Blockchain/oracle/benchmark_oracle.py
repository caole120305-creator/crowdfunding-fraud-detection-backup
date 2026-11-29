"""Measure the local oracle leg. Mock results are not AI E2E results."""

import argparse
import csv
from pathlib import Path

from oracle_bridge import connect, sync_list

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("mock", "live"), required=True)
    p.add_argument("--sync-list", required=True)
    p.add_argument("--api-url", default="http://127.0.0.1:8000")
    p.add_argument("--rpc-url")
    p.add_argument("--deployment", type=Path, default=ROOT / "artifacts_export" / "deployment.json")
    p.add_argument("--abi", type=Path, default=ROOT / "artifacts_export" / "Crowdfunding.abi.json")
    args = p.parse_args()
    w3, contract, signer = connect(args)
    ids = [x.strip() for x in args.sync_list.split(",") if x.strip()]
    rows = sync_list(w3, contract, signer, ids, args.mode, args.api_url)
    target = ROOT / "reports" / (
        "mock_oracle_latency.csv" if args.mode == "mock" else "live_api_oracle_latency.csv"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "campaign_id", "mode", "risk_score", "api_ms", "api_process_ms",
        "tx_confirm_ms", "total_oracle_ms", "gas_used", "tx_hash",
    ]
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    label = "Mock Oracle + Local Chain Latency" if args.mode == "mock" else "Live API + Oracle Latency"
    print(f"{label}: {len(rows)} transactions; wrote {target}")


if __name__ == "__main__":
    main()
