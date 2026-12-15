"""live.py: does the live site serve exactly the files fingerprinted in docs/SHA256SUMS.txt? Standard library only.

python3 lane/live.py <public repo dir> [tries] [wait_seconds]     exit 0 when every file matches, 1 otherwise
"""
import hashlib, pathlib, sys, time, urllib.request

LIVE = "https://pon00050.github.io/us-china-commitments-ledger/"


def mismatches(pub):
    sums = [l.split("  ", 1) for l in (pathlib.Path(pub) / "docs" / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines() if l]
    bad = []
    for h, rel in sums:
        try:
            req = urllib.request.Request(LIVE + rel + f"?v={time.time():.0f}", headers={"Cache-Control": "no-cache", "User-Agent": "ledger-live-check"})
            body = urllib.request.urlopen(req, timeout=30).read()
            if hashlib.sha256(body).hexdigest() != h:
                bad.append(rel)
        except Exception as e:
            bad.append(f"{rel} ({type(e).__name__})")
    return bad, len(sums)


def main():
    pub = sys.argv[1]
    tries = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    wait = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    for t in range(tries):
        bad, n = mismatches(pub)
        if not bad:
            print(f"live: all {n} files match")
            return 0
        print(f"live: try {t + 1}: {len(bad)} of {n} differ: {bad[:5]}")
        time.sleep(wait)
    return 1


if __name__ == "__main__":
    sys.exit(main())
