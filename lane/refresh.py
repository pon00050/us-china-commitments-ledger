"""refresh.py: the automatic lane. Fetch Census and USDA figures, recompute, re-render the figure regions, rebuild the
derived files, and leave the new tree in place for lane/validate.py. Standard library only.

CENSUS_API_KEY=... python3 lane/refresh.py <public repo dir> [--offline]
  --offline   skip the fetch and rebuild from the data files already in the tree (tests)
Exit 1 on any failed instrument control; nothing is written then.
Writes only: data/{state.json, census_by_code.csv, census_monthly.csv, esr_china.csv, measures.csv}, the same under
docs/data/, the figure regions of docs/*.html, docs/sitemap.xml lastmods, and both SHA256SUMS.txt files.
"""
import csv, datetime, hashlib, json, os, pathlib, shutil, sys

LANE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(LANE))
import numbers as N, render  # noqa: E402

LIVE = "https://pon00050.github.io/us-china-commitments-ledger/"
KIND_FROM = {"qty": "census_by_code.csv", "basket": "census_by_code.csv + ag_definition.csv",
             "basket_control": "census_by_code.csv + ag_definition.csv", "esr": "esr_china.csv"}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_sums(base, out_name):
    fs = sorted((p for p in base.rglob("*") if p.is_file() and ".git" not in p.relative_to(base).parts and p.name != out_name), key=lambda p: p.relative_to(base).as_posix())
    (base / out_name).write_text("".join(f"{sha(p)}  {p.relative_to(base).as_posix()}\n" for p in fs), encoding="utf-8", newline="\n")


def main():
    pub = pathlib.Path(sys.argv[1])
    offline = "--offline" in sys.argv
    D = pub / "data"
    defs = N.load_defs(LANE / "measures.json")
    ag = N.load_ag(D / "ag_definition.csv")
    state = json.loads((D / "state.json").read_text(encoding="utf-8"))
    if offline:
        by_code, esr, nonsense = N.read_csv(D / "census_by_code.csv"), N.read_csv(D / "esr_china.csv"), True
    else:
        key = os.environ.get("CENSUS_API_KEY")
        if not key:
            sys.exit("CENSUS_API_KEY not set")
        by_code = N.fetch_census(key, defs, ag)
        nonsense = N.nonsense_empty(key, defs)
        esr = N.fetch_esr()
    monthly = N.aggregate(by_code)
    ctl = {**N.controls(by_code), "nonsense_empty": nonsense}
    latest, m = N.compute(monthly, esr, defs, ag)
    ctl["basket_vs_usda_pass"] = m["C05.ka"]["pass"]
    # Census revises history: a fetch must never lose months the site already showed
    old_through = state.get("census_through")
    if old_through and latest < old_through:
        ctl["no_months_lost"] = False
    else:
        ctl["no_months_lost"] = True
    print(f"census through {latest}; controls {ctl}")
    if not (ctl["hs10_sums_equal_hs4"] and ctl["nonsense_empty"] and ctl["basket_vs_usda_pass"] and ctl["no_months_lost"]):
        sys.exit("CONTROL FAILED: nothing written")
    changed = state.get("m") != m or state.get("census_through") != latest
    state.update({"m": m, "census_through": latest, "controls": ctl})
    if changed:
        state["site"]["last_checked"] = datetime.date.today().isoformat()
    # data files (and their docs/data copies)
    N.write_csv(D / "census_by_code.csv", by_code, ["series", "code", "month", "value_usd", "qty", "unit", "desc"])
    N.write_csv(D / "census_monthly.csv", monthly, ["series", "month", "unit", "qty", "value_usd"])
    N.write_csv(D / "esr_china.csv", esr, ["commodity", "period_ending", "marketing_year", "field", "value"])
    with open(D / "measures.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["key", "row", "label", "kind", "value", "from", "through", "series", "unit", "computed_from"])
        for d in defs["measures"]:
            x = m[d["key"]]
            w.writerow([d["key"], d["row"], d["label"], d["kind"], x["value"], x.get("from", ""), x.get("through", ""), d.get("series", ""), d.get("unit", ""), KIND_FROM[d["kind"]]])
    (D / "state.json").write_bytes(render.canonical(state).encode("utf-8"))
    for name in ("state.json", "census_by_code.csv", "census_monthly.csv", "esr_china.csv", "measures.csv"):
        shutil.copy2(D / name, pub / "docs" / "data" / name)
    # pages: re-render the figure and check-date regions only
    old_pages, sm = {}, (pub / "docs" / "sitemap.xml").read_text(encoding="utf-8")
    old_lm = render.old_lastmods(sm, LIVE)
    for p in sorted((pub / "docs").glob("*.html")):
        old = p.read_text(encoding="utf-8")
        new = render.refill(old, state, defs)
        old_pages[p.name] = (old, new)
        if new != old:
            p.write_text(new, encoding="utf-8", newline="\n")
    for name, (old, new) in old_pages.items():
        loc = LIVE + ("" if name == "index.html" else name)
        lm = render.sitemap_lastmod(name, old, new, old_lm.get(name), state)
        sm = sm.replace(f"<loc>{loc}</loc><lastmod>{old_lm.get(name)}</lastmod>", f"<loc>{loc}</loc><lastmod>{lm}</lastmod>")
    (pub / "docs" / "sitemap.xml").write_text(sm, encoding="utf-8", newline="\n")
    write_sums(pub / "docs", "SHA256SUMS.txt")
    write_sums(pub, "SHA256SUMS.txt")
    print("refresh: figures changed" if changed else "refresh: no figure changed")


if __name__ == "__main__":
    main()
