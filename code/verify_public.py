#!/usr/bin/env python3
"""Recompute every number this site publishes. Standard library only (Python 3.8+). Exit 1 on any difference.

    python3 code/verify_public.py          # offline: file fingerprints; every count in data/headline.csv from the data;
                                           # every Census measure in data/measures.csv from data/census_monthly.csv
    python3 code/verify_public.py --fetch  # also re-download each source URL and report whether each quote still appears
                                           # (a page that changed or blocks scripts is reported, not failed)
"""
import csv, hashlib, html, pathlib, re, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FAILS = []


def rows(name):
    with open(DATA / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def norm(s):
    s = s.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'").replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", "", s).lower()


sums = ROOT / "SHA256SUMS.txt"
if sums.exists():
    for line in sums.read_text(encoding="utf-8").splitlines():
        h, rel = line.split("  ", 1)
        p = ROOT / rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            FAILS.append(f"fingerprint differs: {rel}")

led, com, src = rows("ledger.csv"), rows("commitments.csv"), rows("sources.csv")
calc = {
    "commitments": len(com),
    "texts_differ_yes": sum(r["texts_differ"] == "yes" for r in com),
    "texts_differ_partly": sum(r["texts_differ"] == "partly" for r in com),
    "cells": len(led),
    **{f"cells_{s}": sum(r["state"] == s for r in led) for s in ("proven", "denied_or_delayed", "not_found", "not_searched", "not_due")},
    "expiring_by_2027_01_27": sum(1 for r in com if r["expires"] and r["expires"] <= "2027-01-27"),
    "sources": len(src),
}
for r in rows("headline.csv"):
    if str(calc.get(r["metric"])) != r["value"]:
        FAILS.append(f"headline {r['metric']}: published {r['value']}, recomputed {calc.get(r['metric'])}")

# every Census quantity in data/measures.csv, recomputed from the per-code rows
by_code = rows("census_by_code.csv")
for m in rows("measures.csv"):
    if m["kind"] != "qty":
        continue
    v = sum(float(r["qty"] or 0) for r in by_code if r["series"] == m["series"] and r["unit"] == m["unit"] and m["from"] <= r["month"] <= m["through"])
    if abs(v - float(m["value"])) > 1e-6 * max(1.0, v):
        FAILS.append(f"measure {m['key']}: published {m['value']}, recomputed {v}")

# the farm-goods basket and its control, and the USDA weekly figure, recomputed from the shipped rows
FISH = ("FISH", "CRUSTACEAN", "MOLLUSC", "MOLLUSK", "SHRIMP", "CLAM", "AQUATIC")
ag = rows("ag_definition.csv")


def basket(months):
    tot = 0
    for a in ag:
        if a["level"] == "HS2" and a["action"] == "exclude":
            continue
        s = f"hs{a['hs_code']}" if a["level"] == "HS2" else ("soybeans_hs1201" if a["hs_code"] == "1201" else f"basket_{a['hs_code']}")
        sign = 1 if a["action"] == "include" else -1
        tot += sign * sum(int(r["value_usd"]) for r in by_code if r["series"] == s and r["month"] in months
                          and (a["level"] != "HS10-desc" or any(w in r["desc"].upper() for w in FISH)))
    return tot


esr = rows("esr_china.csv")
for m in rows("measures.csv"):
    if m["kind"] == "basket":
        months = {r["month"] for r in by_code if m["from"] <= r["month"] <= m["through"]}
        v = basket(months)
    elif m["kind"] == "basket_control":
        months = {f"2025-{i:02d}" for i in range(1, 13)}
        v = basket(months) + sum(int(r["value_usd"]) for r in by_code if r["series"] == "soybeans_hs1201" and r["month"] in months)
        v = round((v - 8373885287) / 8373885287 * 100, 2)
    elif m["kind"] == "esr":
        cand = [r for r in esr if r["commodity"] == "801" and r["field"] == "TotalCommitment" and r["marketing_year"] == "Sep 2026/Aug 2027"]
        last = max(cand, key=lambda r: r["period_ending"][6:] + r["period_ending"][:2] + r["period_ending"][3:5])
        v = float(last["value"])
    else:
        continue
    if abs(v - float(m["value"])) > 1e-6 * max(1.0, abs(v)):
        FAILS.append(f"measure {m['key']}: published {m['value']}, recomputed {v}")

if "--fetch" in sys.argv:
    url = {r["id"]: r["url"] for r in src}
    for r in led:
        if r["quote"] and r["source"]:
            try:
                req = urllib.request.Request(url[r["source"]], headers={"User-Agent": "Mozilla/5.0"})
                t = html.unescape(re.sub(r"<[^>]+>", " ", urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")))
                ok = all(norm(q) in norm(t) for q in r["quote"].split(" … "))
                print(f"live {r['row']} rung {r['rung']}: {'quote present' if ok else 'quote NOT present (page changed?)'}")
            except Exception as e:
                print(f"live {r['row']} rung {r['rung']}: {type(e).__name__} (reported, not failed)")

print(f"verify_public: {len(FAILS)} difference(s)")
for x in FAILS:
    print("  -", x)
sys.exit(1 if FAILS else 0)
