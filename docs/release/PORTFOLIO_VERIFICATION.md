# Portfolio candidate verification

## Historical check for the multilingual Demo and UCI release

The baseline for that check was Demo v2 at `59a8598bdeb54ddaa71c5645efcc9ee6c56f3dae`.
Application checks used an isolated copy, a newly initialized Demo database
and existing local dependencies. The working copy and matching lockfile were
used for the TypeScript and browser checks. A new clean-machine dependency
installation was outside this verification.

### Historical checks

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

### Historical reference MRP calculation

Four weeks from 2026-05-18, pooled XGBoost, all finished products, overdue
open Work Order completion assumed, with a 95% service target for integration.

| Output | Matched value |
| --- | --- |
| Planned finished production | 591 Nos |
| Baseline suggested purchases | 27.373 Kg, 332.069 Meter, 1,758 Nos |
| Integrated suggested purchases | 216.479 Kg, 1,391.582 Meter, 5,568 Nos |

### Scope of the historical check

ERPNext snapshots, Olist data and external model inference remain optional and
were outside this test. Localization covers the standalone Demo. Manufacturing
evaluation outputs are frozen. Exact reproduction of the historical replenishment
program remains unresolved. The UCI benchmark can be rerun independently after
downloading the official workbook. See the
[evaluation guide](../PORTFOLIO_EVALUATION.md).

## RFQ portfolio candidate

The RFQ candidate was prepared from the public baseline
`1dd9d8599a8031b738fb39b27aebbc5cdd4db9b8`. The development reference was
`fc220c7ab13e12270fecf0877f9ab4f6e820dcaf` with RFQ work in its working tree.
Both branches were `main`. The public working tree started clean. The
development tree was read only.

The candidate adds four RFQ Python modules (comparison, storage, routes and
Excel), the React workspace, and four test files. Additive changes in the
application factory, procurement router and Procurement Intelligence component
connect the module. The only new runtime package declaration is openpyxl in
the core requirements. The preloaded persistent case was adapted to the
accepted automotive requirements. The existing stateless preview sample and
comparison contract were preserved.

| Check | RFQ candidate result |
| --- | --- |
| Python regression suite | 275 passed, 12 skipped, one existing Starlette test client deprecation warning |
| Backend skips | 11 require local ERPNext lab or analytics snapshots. One manufacturing evaluation test module requires statsmodels. |
| Frontend regression suite | 19 passed |
| TypeScript and production bundle | Passed. Vite warns that the main JavaScript chunk exceeds 500 kB. |
| Browser RFQ workflow | Created and edited RFQs and quotes, verified revision history and marked decision for review, recorded a rationale, awarded, closed, reopened after both browser refresh and backend restart, and loaded the exact built-in case. Both the synchronized browser regression and the expanded portfolio acceptance passed with zero JavaScript exceptions or transport failures. |
| Browser comparison policy | 12 checks covered currency and commercial-term separation, expired and unconfirmed offers, MOQ overbuy, missing data, late lead time and invalid payloads. |
| Existing MRP and sourcing | Browser preview returned 591 planned units. Existing historical price analysis, supplier scorecard and procurement allocation rendered after the sourcing preview returned HTTP 200. |
| Responsive layout | Document widths of 375, 768 and 1,800 px matched all three viewports. The comparison table scrolled in its own container and export was accessible on mobile. |
| XLSX | Downloaded from FastAPI and reopened. Verified four sheets, the closed record and rationale, three active and two superseded quote rows, unit and date formatting, and literal strings for untrusted text. |
| Publication safety | The manifest enumerates exactly the candidate files. Databases, downloaded workbook, caches, private data, credentials and raw datasets are outside the manifest. The manifest contains 273 files (16 added, 12 modified, zero deleted). All 104 local Markdown and image references passed. The development working tree and the protected data hashes remained unchanged. |

Verification ran against a temporary copy of the public candidate, with the
production build served by FastAPI and throwaway SQLite databases. ERPNext,
Olist data, external inference and actual supplier transactions were outside
this check. The [six current RFQ screenshots](../PORTFOLIO_DEMO.md#automotive-sourcing-walkthrough)
were captured from that run and its exported workbook.


## Demo v3 demand dashboard

The release is based on public commit `acf4945a0294d4497255da7b43b49f812fe3542c`.
Validation used a temporary checkout copy, the production frontend build, local
FastAPI and isolated SQLite data. The public dashboard images show the default
weekly chart in [English](../images/dashboard.png) and
[Russian](../images/dashboard-ru.png).

| Check | Demo v3 release result |
| --- | --- |
| Demand integrity | 784 synthetic observations, seven SKUs and 112 consecutive days, July 12 through October 31, 2026. No duplicate SKU/day combinations or negative quantities. |
| Demand schedules | The ratios of mean weekend to weekday demand span 4.7%–105.8% across SKUs. The earlier shared schedule produced ratios of 38.2%–40.9%. |
| Python regression suite | 278 passed and 12 skipped. Eleven skips need private local ERPNext snapshots and one module needs optional statsmodels. The Starlette test client emitted a deprecation warning. |
| Frontend regression and build | 22 tests passed. TypeScript and the Vite production build passed. The main JavaScript chunk exceeds Vite's 500 kB warning threshold. |
| Browser | Default weekly totals, daily switch, SKU and date filters, tooltip units and localized states verified in English, Simplified Chinese and Russian. Document widths matched 375, 768 and 1440 px viewports. |
| Business regression | Four-week pooled XGBoost MRP preview retained 591 planned finished units. Inventory Optimization and historical Procurement Intelligence returned HTTP 200. RFQ creation, revisions, eligibility, restart persistence and Excel export passed. The downloaded workbook reopened with four sheets and reconciled to the synthetic quote amounts. |
| Frozen forecast | Four-week finished-goods XGBoost WAPE recalculated from the frozen CSV as 8.07294013% across 230 observations. Manufacturing and research files retained their hashes. |
| Database safety | Production or existing local database files were untouched. On a test copy, the explicit v2 refresh backed up the database and updated only the demand table. Edited demand and v1 were preserved. The RFQ database remained byte-identical in the Demo refresh test. |

The [publication whitelist](PUBLICATION_FILES.txt) contains 275 files. The
[change inventory](PORTFOLIO_CHANGED_FILES.tsv) contains 2 additions, 16
modifications and zero deletions. Local databases, backups, test workbooks,
build output and original third-party data remain outside the release.
