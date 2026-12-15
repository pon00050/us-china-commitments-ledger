"""numbers.py: fetch the ledger's trade figures and compute them. Standard library only; deterministic.

Used by lane/refresh.py (the automatic lane, run from the public repo's protected main) and by the desk build.
  fetch_census(key, defs, ag)        -> per-code rows (series, code, month, value_usd, qty, unit, desc)
  fetch_esr()                        -> USDA weekly export-sales rows for China (soybeans 801, sorghum 701)
  aggregate(by_code)                 -> per series/month/unit rows; quantities in different units are never added
  controls(by_code, key)             -> instrument checks (HS10 sums equal HS4 every month; an unreleased month is empty)
  compute(monthly, esr, defs, ag)    -> {measure key: value object}  (route 1; tools/check_ledger.py is route 2)
The Census key is sent but never written anywhere.
"""
import csv, datetime, io, json, pathlib, re, ssl, time, urllib.parse, urllib.request

# USDA's ESR server sends its own certificate without the DigiCert intermediate, which Linux cannot fetch by itself.
# The intermediate (DigiCert Global G2 TLS RSA SHA256 2020 CA1, valid to 2031-03-29, taken from the certificate's own
# CA Issuers URL) is added to the system store; verification stays on and still ends at a system-trusted root.
CTX = ssl.create_default_context()
CTX.load_verify_locations(cafile=str(pathlib.Path(__file__).resolve().parent / "usda_intermediate.pem"))
import xml.etree.ElementTree as ET

BASE = "https://api.census.gov/data/timeseries/intltrade/exports/hs"
ESR_URL = "https://esrqs.fas.usda.gov/StaticReports/CWRCountryCommoditySummary.xml"
UA = {"User-Agent": "Mozilla/5.0 (us-china-commitments-ledger refresh)"}
FISH = ("FISH", "CRUSTACEAN", "MOLLUSC", "MOLLUSK", "SHRIMP", "CLAM", "AQUATIC")
FIELDS = ("NetSales", "OutstandingSales", "WeeklyExports", "AccumulatedExports", "TotalCommitment")


def load_defs(path):
    return json.loads(open(path, encoding="utf-8").read())


def load_ag(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def queries(defs, ag):
    q = {
        "soybeans_hs10": ("HS10", "1201*"), "soybeans_hs1201": ("HS4", "1201"),
        "sorghum_hs10": ("HS10", "1007*"), "logs_hs10": ("HS10", "4403*"), "coal_hs10": ("HS10", "2701*"),
    }
    for d in ag:
        if d["level"] == "HS2":
            q[f"hs{d['hs_code']}"] = ("HS2", d["hs_code"])
        elif d["hs_code"] != "1201":
            lvl = "HS10" if d["level"] == "HS10-desc" else d["level"]
            q[f"basket_{d['hs_code']}"] = (lvl, d["hs_code"] + ("*" if lvl == "HS10" else ""))
    return q


def _get(url, tries=2):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90, context=CTX) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code < 500 or i:
                raise
        except (urllib.error.URLError, TimeoutError):
            if i:
                raise
        time.sleep(10)


def _census(key, lvl, code, time_expr, country):
    p = {"get": "E_COMMODITY,ALL_VAL_MO,QTY_1_MO,UNIT_QY1,E_COMMODITY_SDESC", "CTY_CODE": country,
         "COMM_LVL": lvl, "E_COMMODITY": code, "time": time_expr}
    status, body = _get(BASE + "?" + urllib.parse.urlencode(p) + "&key=" + urllib.parse.quote(key))
    t = json.loads(body) if body.strip() else []
    return [dict(zip(t[0], r)) for r in t[1:]] if t else []


def fetch_census(key, defs, ag):
    rows = []
    for series, (lvl, code) in queries(defs, ag).items():
        for d in _census(key, lvl, code, "from " + defs["census_from"], defs["census_country"]):
            rows.append({"series": series, "code": d["E_COMMODITY"], "month": d["time"], "value_usd": d["ALL_VAL_MO"],
                         "qty": d["QTY_1_MO"], "unit": d["UNIT_QY1"], "desc": d["E_COMMODITY_SDESC"]})
        time.sleep(0.3)
    rows.sort(key=lambda r: (r["series"], r["code"], r["month"]))
    return rows


def nonsense_empty(key, defs):
    """A month that cannot have been released yet must return no rows."""
    today = datetime.date.today()
    future = f"{today.year + 1}-{today.month:02d}"
    return len(_census(key, "HS4", "1201", future, defs["census_country"])) == 0


def fetch_esr():
    status, body = _get(ESR_URL)
    out = []
    for e in ET.fromstring(body.encode("utf-8")).iter():
        if e.tag.endswith("Details") and e.get("CountryCode") == "5700" and e.get("CommodityCode") in ("801", "701"):
            for k in FIELDS:
                out.append({"commodity": e.get("CommodityCode"), "period_ending": e.get("PeriodEndingDate"),
                            "marketing_year": e.get("MarketingYear"), "field": k, "value": e.get(k)})
    # second parser over the same text: the two must agree on every China row
    alt = 0
    for d in re.findall(r"<Details [^>]*>", body):
        a = dict(re.findall(r'(\w+)="([^"]*)"', d))
        if a.get("CountryCode") == "5700" and a.get("CommodityCode") in ("801", "701"):
            alt += len(FIELDS)
    if alt != len(out) or not out:
        raise RuntimeError(f"ESR parsers disagree or found nothing ({len(out)} vs {alt})")
    return out


def aggregate(by_code):
    agg = {}
    for r in by_code:
        series = r["series"]
        if series == "basket_1603" and not any(w in r["desc"].upper() for w in FISH):
            continue  # only the fish lines of 1603 are subtracted; meat extracts stay in chapter 16
        k = (series, r["month"], r["unit"])
        q, v = agg.get(k, (0.0, 0))
        agg[k] = (q + float(r["qty"] or 0), v + int(r["value_usd"]))
    return [{"series": s, "month": m, "unit": u, "qty": q, "value_usd": v} for (s, m, u), (q, v) in sorted(agg.items())]


def controls(by_code):
    """HS10 soybean lines must sum to the HS4 total in every month (the API's own internal consistency)."""
    h10, h4 = {}, {}
    for r in by_code:
        if r["series"] == "soybeans_hs10":
            h10[r["month"]] = h10.get(r["month"], 0) + int(r["value_usd"])
        elif r["series"] == "soybeans_hs1201":
            h4[r["month"]] = h4.get(r["month"], 0) + int(r["value_usd"])
    bad = [m for m in h4 if h10.get(m) != h4[m]]
    return {"hs10_sums_equal_hs4": not bad and bool(h4), "mismatch_months": bad}


def months_between(a, b):
    y, m = int(a[:4]), int(a[5:])
    out = []
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def basket_by_month(monthly, ag):
    val = {}
    for r in monthly:
        val.setdefault(r["series"], {}).setdefault(r["month"], 0)
        val[r["series"]][r["month"]] += int(r["value_usd"])
    out = {}
    for d in ag:
        if d["level"] == "HS2":
            if d["action"] == "exclude":
                continue
            s = f"hs{d['hs_code']}"
        elif d["hs_code"] == "1201":
            s = "soybeans_hs1201"
        else:
            s = f"basket_{d['hs_code']}"
        sign = 1 if d["action"] == "include" else -1
        for m, v in val.get(s, {}).items():
            out[m] = out.get(m, 0) + sign * v
    return out


def compute(monthly, esr, defs, ag):
    latest = max(r["month"] for r in monthly)
    basket = basket_by_month(monthly, ag)
    soy4 = {}
    for r in monthly:
        if r["series"] == "soybeans_hs1201":
            soy4[r["month"]] = soy4.get(r["month"], 0) + int(r["value_usd"])
    st = {}
    for d in defs["measures"]:
        if d["kind"] in ("qty", "basket"):
            ms = [m for m in months_between(d["start"], min(d["end"], latest))]
            if d["kind"] == "qty":
                v = sum(float(r["qty"]) for r in monthly if r["series"] == d["series"] and r["unit"] == d["unit"] and r["month"] in ms)
            else:
                v = sum(basket.get(m, 0) for m in ms)
            st[d["key"]] = {"value": v, "from": d["start"], "through": ms[-1] if ms else None, "months": len(ms)}
        elif d["kind"] == "esr":
            rows = [r for r in esr if r["commodity"] == d["commodity"] and r["marketing_year"] == d["marketing_year"] and r["field"] == d["field"]]
            last = max(rows, key=lambda r: datetime.datetime.strptime(r["period_ending"], "%m/%d/%Y"))
            st[d["key"]] = {"value": float(last["value"]), "through": datetime.datetime.strptime(last["period_ending"], "%m/%d/%Y").date().isoformat()}
        elif d["kind"] == "basket_control":
            ms = months_between(d["year"] + "-01", d["year"] + "-12")
            ours = sum(basket.get(m, 0) for m in ms) + sum(soy4.get(m, 0) for m in ms)
            gap = (ours - d["published_usd"]) / d["published_usd"]
            st[d["key"]] = {"value": round(gap * 100, 2), "ours_usd": ours, "published_usd": d["published_usd"], "pass": abs(gap) <= d["tolerance"]}
    return latest, st


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))
