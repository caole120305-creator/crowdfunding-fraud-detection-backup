import os, json, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "http://127.0.0.1:8000"
CAMPAIGN = "C012"
INTERVAL = 15
AUTO = os.environ.get("CROWDTRUST_AUTO_COMMIT") == "YES"
CONTRACT = "0x9fE46736679d2D9a65F0992F2272dE9f3c7fa6e0"
LOG = Path(__file__).with_name("hybrid_auto_log.jsonl")

def record(event, **data):
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "campaign": CAMPAIGN,
        **data
    }
    line = json.dumps(entry, ensure_ascii=False)
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")

def preview():
    url = f"{API}/blockchain/hybrid-preview/{CAMPAIGN}"
    with urllib.request.urlopen(url, timeout=90) as r:
        return json.load(r)

def commit(p):
    chain = p["chain"]
    score = int(p["after"]["risk_score"])

    if not (
        p["campaign_id"] == "C012"
        and chain["chain_id"] == 31337
        and chain["contract_address"].lower() == CONTRACT.lower()
        and chain["status"] == "NORMAL"
        and not chain["withdrawn"]
        and p["new_chain_donations"] > 0
        and p["onchain_needs_update"]
        and p["write_enabled"]
        and 0 <= score <= 50
    ):
        record("COMMIT_BLOCKED", score=score)
        return

    payload = json.dumps({
        "campaign_id": CAMPAIGN,
        "fingerprint": p["fingerprint"],
        "expected_score": score,
        "confirmed": True,
        "acknowledge_limitations": True
    }).encode("utf-8")

    req = urllib.request.Request(
        API + "/blockchain/hybrid-commit",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Origin": "http://127.0.0.1:5500"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=90) as r:
        result = json.load(r)

    record("ORACLE_RESULT", result=result)

print(f"CROWDTRUST WATCHER | {CAMPAIGN}")
print("MODE:", "AUTO COMMIT" if AUTO else "READ ONLY")

previous = None

try:
    while True:
        try:
            p = preview()
            current = (
                p["fingerprint"],
                p["new_chain_donations"]
            )

            if previous is None:
                record(
                    "BASELINE",
                    donations=current[1],
                    hybrid=p["after"]["risk_score"],
                    onchain=p["chain"]["risk_score"]
                )

            elif current != previous:
                # Mark first: no automatic retry of an uncertain transaction.
                previous = current

                record(
                    "NEW_BLOCKCHAIN_DATA",
                    donations=current[1],
                    hybrid=p["after"]["risk_score"],
                    onchain=p["chain"]["risk_score"],
                    needs_update=p["onchain_needs_update"]
                )

                if p["onchain_needs_update"]:
                    if AUTO:
                        commit(p)
                    else:
                        record("DRY_RUN_UPDATE_REQUIRED")
                else:
                    record("ALREADY_SYNCED")

            previous = current

        except Exception as exc:
            record("ERROR", message=str(exc))

        time.sleep(INTERVAL)

except KeyboardInterrupt:
    print("WATCHER STOPPED")
