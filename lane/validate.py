"""validate.py: may an automatic refresh be published without the owner? Deterministic, no model.

python3 lane/validate.py <old public tree> <new public tree>      prints AUTO or REJECT with reasons; exit 0 only for AUTO

AUTO only if all hold:
 1. no file is added or removed, and every changed file is on the allowlist below;
 2. in every page, the text outside the <!--auto:...--> regions is byte-identical, and every region is exactly what
    lane/render.py renders from the new data/state.json (so a figure can change, a word cannot);
 3. data/state.json changes only in the figure fields (m, census_through, controls, site.last_checked), and the
    instrument controls in it passed;
 4. docs/data/ is an exact copy of data/ for the shipped files; sitemap.xml differs only in <lastmod> values;
 5. code/verify_public.py passes on the new tree (fingerprints, counts, and every figure by a second route).
"""
import json, pathlib, re, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import render  # noqa: E402

ALLOW = {"data/state.json", "data/census_by_code.csv", "data/census_monthly.csv", "data/esr_china.csv", "data/measures.csv",
         "docs/data/state.json", "docs/data/census_by_code.csv", "docs/data/census_monthly.csv", "docs/data/esr_china.csv",
         "docs/data/measures.csv", "docs/sitemap.xml", "docs/SHA256SUMS.txt", "SHA256SUMS.txt"}
STATE_KEYS = {"m", "census_through", "controls", "site"}


def files(root):
    return {p.relative_to(root).as_posix(): p for p in pathlib.Path(root).rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}


def main():
    old, new = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    fo, fn = files(old), files(new)
    why = []
    if set(fo) != set(fn):
        why.append(f"files added or removed: {sorted(set(fo) ^ set(fn))[:10]}")
    changed = sorted(k for k in set(fo) & set(fn) if fo[k].read_bytes() != fn[k].read_bytes())
    defs = json.loads((pathlib.Path(__file__).resolve().parent / "measures.json").read_text(encoding="utf-8"))
    st_new = json.loads((new / "data" / "state.json").read_text(encoding="utf-8"))
    st_old = json.loads((old / "data" / "state.json").read_text(encoding="utf-8"))
    for k in changed:
        if k.startswith("docs/") and k.endswith(".html"):
            a, b = fo[k].read_text(encoding="utf-8"), fn[k].read_text(encoding="utf-8")
            if render.strip_regions(a) != render.strip_regions(b):
                why.append(f"{k}: text changed outside the figure regions")
            if render.refill(b, st_new, defs) != b:
                why.append(f"{k}: a region is not exactly what render.py renders from the new state")
        elif k not in ALLOW:
            why.append(f"{k}: not on the allowlist")
    for k in set(st_old) | set(st_new):
        if k not in STATE_KEYS and st_old.get(k) != st_new.get(k):
            why.append(f"data/state.json: field {k} changed")
    if {k: v for k, v in st_old.get("site", {}).items() if k != "last_checked"} != {k: v for k, v in st_new.get("site", {}).items() if k != "last_checked"}:
        why.append("data/state.json: site fields other than last_checked changed")
    c = st_new.get("controls", {})
    if not (c.get("hs10_sums_equal_hs4") and c.get("nonsense_empty") and st_new["m"].get("C05.ka", {}).get("pass")):
        why.append(f"instrument controls did not all pass: {c}")
    for name in ("state.json", "census_by_code.csv", "census_monthly.csv", "esr_china.csv", "measures.csv"):
        if (new / "data" / name).read_bytes() != (new / "docs" / "data" / name).read_bytes():
            why.append(f"docs/data/{name} is not a copy of data/{name}")
    if "docs/sitemap.xml" in changed:
        strip = lambda s: re.sub(r"<lastmod>[^<]*</lastmod>", "", s)
        if strip(fo["docs/sitemap.xml"].read_text(encoding="utf-8")) != strip(fn["docs/sitemap.xml"].read_text(encoding="utf-8")):
            why.append("docs/sitemap.xml changed beyond lastmod")
    vp = subprocess.run([sys.executable, "-I", "-B", str(new / "code" / "verify_public.py")], capture_output=True, text=True)
    if vp.returncode != 0:
        why.append("verify_public failed: " + vp.stdout.strip().splitlines()[-1] if vp.stdout.strip() else "verify_public failed")
    if why:
        print("REJECT")
        for w in why:
            print("  -", w)
        return 1
    if not changed:
        print("AUTO (no change)")
        return 0
    print(f"AUTO: {len(changed)} files changed: {changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
