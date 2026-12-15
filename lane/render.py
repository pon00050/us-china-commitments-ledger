"""render.py: the only code that turns data/state.json into page text. Deterministic, standard library only.

The desk build fills @@AUTO:KEY@@ placeholders with fill(); the automatic lane re-fills the wrapped regions
<!--auto:KEY-->…<!--/auto:KEY--> in already-published pages with refill(); lane/validate.py checks that a refreshed page
differs from the published one only inside those regions and that each region is exactly what this file renders.
Adapted from masga-ledger's lane/render.py.
"""
import datetime, html, json, re

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def canonical(state):
    return json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def _period(a, b):
    ya, ma, yb, mb = a[:4], int(a[5:]), b[:4], int(b[5:])
    if ya == yb:
        return f"{MONTHS[ma - 1]} {ya}" if ma == mb else f"{MONTHS[ma - 1]}–{MONTHS[mb - 1]} {ya}"
    return f"{MONTHS[ma - 1]} {ya}–{MONTHS[mb - 1]} {yb}"


def _day(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def measure_text(fmt, m, d):
    v = m["value"]
    if fmt == "mt":
        return f"{v / 1e6:.2f} Mt ({_period(m['from'], m['through'])})"
    if fmt == "mt_of":
        return f"{v / 1e6:.2f} Mt ({_period(m['from'], m['through'])}), {v / d['target']:.0%} of {d['target'] / 1e6:.0f} Mt"
    if fmt == "kt_of":
        return f"{v / 1000:.2f} Mt by {_day(m['through'])}, {v / d['target']:.0%} of {d['target'] / 1000:.0f} Mt"
    if fmt == "m3":
        return f"{v:,.0f} cubic metres ({_period(m['from'], m['through'])})"
    if fmt == "bn_pace":
        pace = v * 12 / m["months"] if m["months"] else 0
        return f"${v / 1e9:.2f}bn ({_period(m['from'], m['through'])}), a full-year pace of about ${pace / 1e9:.1f}bn"
    if fmt == "pct_gap":
        return f"{abs(v):.1f}%"
    raise ValueError(fmt)


def regions(state, defs):
    out = {"site.last_checked": html.escape(state["site"]["last_checked"])}
    w = sorted(state.get("watch", []), key=lambda x: (x["date"], x["id"]))
    out["watch.en"] = ("<table><thead><tr><th>Date</th><th>What to watch</th></tr></thead><tbody>"
                       + "".join(f"<tr><td>{html.escape(x['date'])}</td><td>{html.escape(x['title_en'])}</td></tr>" for x in w)
                       + "</tbody></table>")
    for d in defs["measures"]:
        m = state["m"].get(d["key"])
        out[f"m.{d['key']}"] = html.escape(measure_text(d["fmt"], m, d)) if m else "not available"
    return out


def wrap(key, inner):
    return f"<!--auto:{key}-->{inner}<!--/auto:{key}-->"


def fill(page_html, state, defs):
    """Build time: replace @@AUTO:KEY@@ placeholders (a whole <p> for block regions, inline otherwise)."""
    for k, v in regions(state, defs).items():
        page_html = page_html.replace(f"<p>@@AUTO:{k}@@</p>", wrap(k, v)).replace(f"@@AUTO:{k}@@", wrap(k, v))
    if "@@AUTO:" in page_html:
        raise ValueError("unknown @@AUTO:...@@ placeholder in page")
    return page_html


REGION = re.compile(r"<!--auto:([\w.]+)-->.*?<!--/auto:\1-->", re.S)


def refill(page_html, state, defs):
    """Refresh time: re-render every wrapped region from the state. Unknown region keys are an error."""
    r = regions(state, defs)

    def sub(m):
        if m.group(1) not in r:
            raise ValueError(f"unknown region {m.group(1)}")
        return wrap(m.group(1), r[m.group(1)])
    return REGION.sub(sub, page_html)


def strip_regions(page_html):
    """The page with every region emptied: what must stay byte-identical across an automatic refresh."""
    return REGION.sub(lambda m: f"<!--auto:{m.group(1)}--><!--/auto:{m.group(1)}-->", page_html)


CHECK_DATE_REGIONS = ("site.last_checked",)


def page_content(page_html):
    """The page with its check-date region emptied: what counts as the page's content for sitemap lastmod."""
    for k in CHECK_DATE_REGIONS:
        page_html = re.sub(rf"<!--auto:{re.escape(k)}-->.*?<!--/auto:{re.escape(k)}-->", f"<!--auto:{k}--><!--/auto:{k}-->", page_html, flags=re.S)
    return page_html


def old_lastmods(sitemap_xml, live_url):
    out = {}
    for loc, lm in re.findall(r"<loc>([^<]*)</loc><lastmod>([^<]*)</lastmod>", sitemap_xml or ""):
        if loc.startswith(live_url):
            out[loc[len(live_url):] or "index.html"] = lm
    return out


def sitemap_lastmod(out_name, old_html, new_html, old_lastmod, state):
    if old_html is not None and old_lastmod and page_content(old_html) == page_content(new_html):
        return old_lastmod
    return state["site"]["last_checked"]
