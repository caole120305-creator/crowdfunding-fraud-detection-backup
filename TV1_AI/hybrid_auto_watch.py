import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "http://127.0.0.1:8000"
CAMPAIGN = "C012"
INTERVAL = 15
LOG = Path(__file__).with_name("hybrid_watcher_log.jsonl")

def get_preview():
    url = API + "/blockchain/hybrid-preview/" + CAMPAIGN
    with urllib.request.urlopen(url, timeout=90) as response:
        return json.load(response)

def log_event(kind, data):
    record = {
        "time": datetime.now(timezone.utc).isoformat(),
        "event": kind,
        "campaign": CAMPAIGN,
        **data
    }
    print(json.dumps(record, ensure_ascii=False), flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

print("CROWDTRUST AUTO WATCHER - READ ONLY")
print("Dang theo doi C002. Nhan Ctrl+C de dung.")

previous = None

try:
    while True:
        try:
            p = get_preview()
            current = (
                p["fingerprint"],
                p["new_chain_donations"]
            )

            if previous is None:
                log_event("BASELINE", {
                    "donations": current[1],
                    "hybrid_score": p["after"]["risk_score"],
                    "onchain_score": p["chain"]["risk_score"]
                })

            elif current != previous:
                log_event("NEW_BLOCKCHAIN_DATA", {
                    "donations": current[1],
                    "hybrid_score": p["after"]["risk_score"],
                    "onchain_score": p["chain"]["risk_score"],
                    "needs_update": p["onchain_needs_update"]
                })

                if p["onchain_needs_update"]:
                    print("ORACLE UPDATE REQUIRED - REVIEW FIRST")
                else:
                    print("AI va Blockchain da dong bo.")

            previous = current

        except Exception as exc:
            print("WATCHER ERROR:", str(exc))

        time.sleep(INTERVAL)

except KeyboardInterrupt:
    print("Watcher da dung.")

