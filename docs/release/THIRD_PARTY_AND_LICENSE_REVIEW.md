# Approved license structure and third-party boundaries

Owner approval recorded 2026-11-23. Copyright holder: **Linus Wang**.
The owner explicitly approved the following arrangement; these are now applied
licenses rather than proposals. Git commit/push/publication approval is separate.

| Material | Applied terms | Scope / publication decision |
| --- | --- | --- |
| Original source code and associated documentation | [MIT](../../LICENSE), copyright 2026 Linus Wang | Original Linvanta material only; data, screenshots and third-party exceptions below take precedence. |
| Original synthetic datasets and tabular evaluation results | [CC BY 4.0](../../LICENSE-DATA.md) | Synthetic v1 CSVs and metadata; six frozen result CSVs and their manifest. Original bytes retained. |
| Five selected screenshots | Public display in the Linvanta GitHub repository approved | Exact image list and limits in [asset notices](../../THIRD_PARTY_NOTICES.md); no broader image-reuse grant is implied. |
| React, React DOM, Recharts, Vite | Upstream MIT declarations | Dependency manifests/lockfile included; installed packages are not redistributed. Preserve upstream notices in any package/bundle redistribution. |
| TypeScript | Upstream Apache-2.0 declaration | Same boundary; do not replace its terms with Linvanta's MIT license. |
| Python dependencies | Their respective upstream licenses | Requirements identify dependencies; no wheels/virtual environments included. Not a complete transitive legal audit. |
| Olist material | Recorded CC BY-NC-SA 4.0 and applicable upstream terms | Attribution/provenance/aggregate quality observations included; no original CSVs, customer-level samples or derived DuckDB. Not relicensed under MIT/CC BY 4.0. |
| ERPNext/Frappe | Separate upstream terms | No server distribution, site files, private business records or snapshots included. |
| Historical Plotly HTML | Exact bundled vendor-notice review unresolved | Withheld; original manifest hash remains unchanged. Included CSV evidence and core planning do not require it. |
| Historical administrative seed tools and legacy entry points | Outside this public release | Not copied; original development files and history remain untouched. |

[MIT official text](https://opensource.org/license/mit) ·
[CC BY 4.0 legal terms](https://creativecommons.org/licenses/by/4.0/legalcode) ·
[Olist attribution](../../data/olist/README.md) ·
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) ·
[Plotly.js upstream license](https://github.com/plotly/plotly.js/blob/main/LICENSE)

No third-party material is relicensed by these owner grants. No authorization to
publish actual enterprise data, claim operational savings or imply product/vendor
endorsement follows from licensing. Historical source-reproducibility limitations
remain disclosed in the README; no numerical evidence was recalculated.

The independent public directory has fresh empty Git history and no remote.
No original-development index removal or history reuse is necessary. The
publication manifest now includes the three added licensing/notice files.
