# Data

| File | One line per |
|---|---|
| `ledger.csv` | rung of a commitment: state, source, quote, URL, fingerprint of the saved source, measure, search log, note |
| `commitments.csv` | commitment: US text, China's text with translation, whether they differ, status, evidence grade, expiry |
| `measures.csv` | figure shown on the site: value, the months it covers, and the file it is computed from |
| `census_by_code.csv` | US exports to China by trade code and month (Census API) |
| `census_monthly.csv` | the same, added up by series, month and unit (units are never added together) |
| `esr_china.csv` | USDA weekly export sales to China (soybeans, sorghum) |
| `ag_definition.csv` | HS code in or out of the agricultural definition (WTO Agreement on Agriculture, Annex 1) |
| `sources.csv` | source: URL, check method, saved file and its SHA-256 |
| `revisions.csv` | change to a row: date, field, old value, new value, reason |
| `headline.csv` | count quoted on the site, and the file it is computed from |
| `mofcom_title_search.json` | the search behind every "searched, not found" rung: the lists read, each query and its hits, and the known-answer and nonsense controls |
| `state.json` | the check date, the dates-to-watch table, and every figure on the site |

This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.
