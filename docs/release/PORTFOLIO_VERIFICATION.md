# Portfolio candidate verification

The published baseline is Demo v2 at `59a8598bdeb54ddaa71c5645efcc9ee6c56f3dae`.
Application checks used an isolated copy, a newly initialized Demo database
and existing local dependencies. The working copy and matching lockfile were
used for the TypeScript and browser checks. A new clean-machine dependency
installation was outside this verification.

## Checks

| Check | Evidence |
| --- | --- |
| Backend regression suite | `pytest tests -q -ra` reported 255 passed and 12 skipped. Eleven skips require local ERPNext snapshots and one module requires optional manufacturing forecasting dependencies. A Starlette TestClient/httpx deprecation warning was reported. |
| Frontend unit tests | 16 passed, including dictionary completeness and preservation of fixture identifiers. |
| TypeScript and Vite production build | Both passed. Vite emitted a 500 kB chunk size warning for the approximately 802.5 kB minified JS bundle. |
| Browser localization | English default, Chinese/Russian switching, saved preference, chart and KPI translation, localized loading/error/empty states and 375/768/1440 px layouts passed. |
| Isolated first run | The frontend, Demo overview and MRP options returned HTTP 200. The Demo returned 784 SKU-day observations. |
| Planning UI | Five calculation-preview endpoints returned HTTP 200. Baseline and integrated MRP business quantities matched the API and rendered values. Scenario, sourcing and inventory-policy evidence rendered. The screenshot run observed no unexpected HTTP errors, JavaScript exceptions or network transport failures. |
| Independent research | Five unit tests passed. The exported 26 origins, 4,160 predictions, 160 SKU metrics and four model metrics reconciled independently. Eight output hashes match the source. |
| Publication and privacy | 257 allowlisted files, 37 additions, 20 modifications, zero staged changes. All 93 local Markdown links and image targets passed. A targeted scan found no recognized credentials, personal email, machine-specific paths or excluded artifacts. |
| Manufacturing evidence | All 27 dataset CSVs and all six distributed historical evaluation CSVs match their published SHA-256 manifests. Historical generated Plotly HTML stays excluded. |

Six images were captured from the candidate in installed headless Chrome.
No credentials, private data, database files or remote services were used.
Temporary browser captures and test logs are outside the publication allowlist.
Hash verification matched 122 protected source files across the development,
release and research locations. The development checkout status and HEAD matched
the initial audit.

## Reference MRP calculation

Four weeks from 2026-05-18, pooled XGBoost, all finished products, overdue
open Work Order completion assumed, with a 95% service target for integration.

| Output | Matched value |
| --- | --- |
| Planned finished production | 591 Nos |
| Baseline suggested purchases | 27.373 Kg, 332.069 Meter, 1,758 Nos |
| Integrated suggested purchases | 216.479 Kg, 1,391.582 Meter, 5,568 Nos |

## Remaining scope

ERPNext snapshots, Olist data and external model inference remain optional and
were outside this test. Localization covers the standalone Demo. Manufacturing
evaluation outputs are frozen. Exact reproduction of the historical replenishment
program remains unresolved. The UCI benchmark can be rerun independently after
downloading the official workbook. See the
[evaluation guide](../PORTFOLIO_EVALUATION.md).

The [publication allowlist](PUBLICATION_FILES.txt) names every candidate file.
The [change list](PORTFOLIO_CHANGED_FILES.tsv) compares it with the published
baseline. This candidate is prepared locally and awaits approval for staging,
commit and push.
