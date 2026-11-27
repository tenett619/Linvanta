# Linvanta architecture

The standalone application runs React 19, TypeScript and Vite on the client and
FastAPI on the server. FastAPI serves the production UI and JSON APIs from the
same localhost origin. Python services perform the planning calculations.

```mermaid
flowchart LR
    UI["React browser and locale context"] --> API["FastAPI"]
    API --> D["Demo overview and scenario preview"]
    API --> P["MRP, inventory policies and sourcing previews"]
    API --> O["Optional ERPNext, Olist and AI workspaces"]
    API --> Q["RFQ comparison, lifecycle and Excel export"]
    Q --> R[("Dedicated RFQ SQLite")]
    D --> S[("Local Demo SQLite")]
    P --> M["Synthetic manufacturing CSVs and frozen forecasts"]
    O --> X["Separate snapshots or configured model service"]
    U["UCI Online Retail II workbook"] --> B["Independent Python benchmark"]
    B --> E["Audits, prediction CSVs and charts"]
```

| Source | Consumer | Contract |
| --- | --- | --- |
| Generated Demo fixtures (v3 on first run) | Demo Overview, Suppliers, Procurement, Scenario Analysis | `GET /api/demo/overview` and `POST /api/demo/scenario`; local SQLite initialized on first run; chart aggregation in React |
| Manufacturing synthetic CSVs and frozen forecasts | MRP, inventory policy, scenarios and sourcing | `/api/mrp`, `/api/inventory/optimization`, `/api/procurement`; calculation previews |
| User-entered quotations and a bundled synthetic case | RFQ workspace | `/api/procurement/rfq/records`; dedicated local SQLite, revision and decision history; Excel generated from the saved record |
| Independently supplied ERPNext snapshots | Optional analytics and inventory workspaces | Read-only application views; public demo ships without site data |
| Independently supplied Olist database | Optional e-commerce analytics | Historical Olist routes; raw data and analytical database are absent from the public package |
| Configured language model and available read tools | Optional AI Analyst | Backend-side model requests; inference is outside the standalone acceptance scope |
| UCI Online Retail II | Independent research CLI | No runtime imports or API traffic between the benchmark and the application |

The React locale context defaults to English and persists the chosen locale in
browser storage. It formats numbers, dates and currency at presentation time
without changing server request or response fields. Fixture status labels are
localized; identifiers such as SKUs and supplier names are preserved.

Forecast training runs offline. Planning reads published forecasts and
computes outputs from the specified planning date and assumptions. API previews
do not create purchase, manufacturing or inventory documents. See the
[application guide](USER_GUIDE.md) and [workflow](PORTFOLIO_WORKFLOW.md).

RFQ decisions stay within the local application. Forecast, MRP and historical
supplier previews neither populate nor change RFQ records. See the
[RFQ workflow and storage boundaries](RFQ_PROCUREMENT.md).
