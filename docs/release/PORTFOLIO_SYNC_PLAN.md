# Portfolio consolidation and publication plan

## Audited baseline

GitHub `tenett619/Linvanta` is public and its default branch is `main`.
The GitHub API and the clean publication workspace identified the same commit,
`59a8598bdeb54ddaa71c5645efcc9ee6c56f3dae`, Demo Dashboard v2. The matching
commit identifies the same 220-file tree. The initial v1.0 commit is `c1ce60d`.
The separate development checkout is dirty on `main` at `fc220c7` and has no
configured remotes. The benchmark directory has no independent Git history.

## File-level synchronization

| Origin | Paths in this candidate | Treatment |
| --- | --- | --- |
| Development checkout | `frontend/index.html`, `frontend/src/main.tsx`, `frontend/src/style.css`, `frontend/src/ui.tsx`, `frontend/src/Provenance.tsx`, `frontend/src/OverviewDashboard.tsx`, `frontend/src/overview/charts.tsx`, `frontend/src/overview/panels.tsx` | Reviewed Demo presentation and narrowly scoped shared header changes |
| Development checkout | `frontend/src/i18n/{LocaleProvider.tsx,demo-text.ts,messages.ts}`, `frontend/tests/{demo-overview.browser.mjs,i18n.test.mjs}` | Add dictionaries, locale context, fixture label adapter and tests |
| Independent benchmark | `research/uci-forecast-benchmark/` | Copy the source, dependency lock, configuration, tests, English report, attribution, acquisition evidence and eight evaluated artifacts, including two charts. Scientific outputs retain source hashes. |
| Publication workspace | `README.md`, `docs/PORTFOLIO_*.md`, `docs/images/*.png`, `docs/release/`, `THIRD_PARTY_NOTICES.md` | Document the standalone workflow and capture genuine release-candidate screenshots. |
| Existing public baseline | `sc_platform/`, `data/`, dependency manifests and existing business tests | Preserve unchanged. |

The definitive file allowlist is [PUBLICATION_FILES.txt](PUBLICATION_FILES.txt).
[PORTFOLIO_CHANGED_FILES.tsv](PORTFOLIO_CHANGED_FILES.tsv) identifies files
added or updated against the published Demo v2 baseline.

Publication excludes the UCI workbook, download fragments, Python environments,
caches, independent integrity logs, credentials, database extracts, private
ERPNext records and Olist sources. The parent development history remains separate.
