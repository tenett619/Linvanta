# Linvanta v1.0 — Clean public release preparation

## Demo Dashboard v2 update

The current publication manifest lists **220 files**. The two additions are the
versioned Demo fixture generator and the optional Demo browser acceptance test.
The Dashboard screenshot was recaptured from the running v2 application with
all seven SKU series selected. Demo data remains synthetic and separate from
the frozen manufacturing benchmarks. SQLite databases and timestamped backups
are excluded.

The remaining sections record the initial v1.0 publication preparation and
its historical file counts and Git state.

Prepared 2026-11-23. This is a standalone release tree, copied from the reviewed
allowlist into a separate directory. No original development history is included.

## Publication inventory

- Exactly **218 publication files**, listed in `PUBLICATION_FILES.txt`; all source
  paths were checked for containment, regular-file type and symlink components
  before copying. Relative paths are preserved. No symlinks were copied.
- All frontend/backend business source, synthetic CSVs, manifests, frozen CSV
  evaluation results, tests and five approved screenshot candidates are retained.
- No private database, ERPNext snapshot/site file, Olist raw data, actual `.env`,
  backup, log, virtual environment, installed dependency or old `.git` was copied.
- `EXCLUDED_FILES.tsv` documents excluded candidates and categories. Only the
  empty-credential `.env.example` is included as configuration guidance.
- This tree contains a newly initialized empty Git repository on `main`, with
  zero commits, zero remotes, no staged files and no copied template hooks.
  The 218 count excludes this new Git bookkeeping directory.

## Release-only documentation adjustments

No application code, formulas, source datasets or frozen numerical results were
changed. Only copies of publication documentation were adjusted:

1. Replace the historical chart HTML hyperlink with a clear withheld-artifact
   explanation. Historical manifests retain their original HTML checksum, but no
   active documentation link pretends that the HTML is distributed.
2. Replace machine-specific temporary path examples with `mktemp` variables.
3. Replace obsolete original-repository index-removal instructions with the
   fresh-repository process described here. No `git rm` is needed or authorized.
4. Apply owner-approved MIT/code and CC BY 4.0/authored-data terms for copyright
   holder Linus Wang, with separate third-party and screenshot notices.

All original development files and Git state remain unchanged. The original
copies of historical documentation were not rewritten. Source and frozen data
copies remain byte-for-byte identical to their approved originals.

## Checks completed in this preparation

| Check | Result |
| --- | --- |
| Explicit file inventory / source containment / symlinks | 215 files, all contained regular files; no escaping symlinks |
| Excluded artifact check | No excluded file/category present in the release tree |
| Local secret/privacy scan | No recognized live token/private key, personal email, deployed private endpoint, embedded URL password or machine-specific local-path signature detected |
| Documentation and images | Local Markdown targets and README image links resolve; withheld HTML has no working hyperlink |
| Source/dependency completeness | Local imports and requirements include files checked; frontend manifest/lock preserved |
| TypeScript and Vite build | Passed in a separate temporary verification copy using existing installed dependencies; 448 modules; existing >500 kB chunk advisory remains |
| Standalone FastAPI production root | HTTP 200 using the built verification copy |
| Demo overview / MRP options | Both HTTP 200; Demo classified SYNTHETIC |
| Default entry | Frontend source selects Demo initially; existing navigation is retained |
| Outbound service attempts | Zero; requests client explicitly blocked during smoke check |
| Original-project integrity | Original tracked/untracked file hashes, protected database hashes, Git HEAD/status/index compared with baseline |
| Dataset and frozen evidence integrity | Original manifest/data bytes preserved; no retraining, regeneration or result recalculation |
| Fresh Git isolation | Empty main branch, no commits/remotes/staged files or inherited development objects |

Validation used a second temporary copy, not this clean release directory.
Build output, installed-dependency links and the newly initialized Demo test store
exist only in that temporary copy. No dependencies were installed. No services,
Docker containers, ERPNext or external AI connections were started for these checks.
The backend smoke used an in-process test client; the HTTP 200 checks do not
constitute a new browser UI audit or new historical business evaluation.

Actual network installation on a clean machine was not performed. README install
commands reference included requirements and the npm lockfile, and the copied
application builds/runs with existing compatible dependencies. Python profiles
are not a complete transitive lockfile. The existing TestClient deprecation
warning and frontend bundle-size advisory remain; no automatic fixes were made.
Pattern scanning is not a guarantee against every possible undiscovered secret.

## Historical evidence and portfolio boundaries

Previously completed desktop/browser and numerical acceptance remains historical
acceptance, not newly repeated here. All evaluation data is SYNTHETIC. The README
uses **8.07%** four-week pooled-XGBoost WAPE and explains the 20 paired historical
replenishment experiments and their 19.0% relative stockout-rate / 5.11% inventory-
value changes. These are not enterprise savings or actual company production.

The historical replenishment source digest differs from the refactored current
file. Frozen tabular evidence is retained; exact reproduction of the original
full simulation program remains unestablished. The omitted Plotly bundle and
original recorded manifest are not regenerated or silently reconciled.
Optional ERPNext/Olist datasets and AI services are not included or claimed live.

## Final licensing and release verification

The owner confirmed **Linus Wang** as copyright holder and approved the licensing
arrangement on 2026-11-23. These files were added only in this independent tree:

- `LICENSE`: standard MIT text, copyright 2026 Linus Wang.
- `LICENSE-DATA.md`: CC BY 4.0 grant, exact data scope, attribution and canonical
  legal-code links. No additional license restrictions are imposed.
- `THIRD_PARTY_NOTICES.md`: separates upstream material and records public-display
  authorization for the five screenshots without inventing broader image rights.

The publication manifest now lists **218 files**. README and the license review
were updated to remove obsolete pending-owner-license statements. No original
source, dataset, frozen result, manifest or screenshot changed. No third-party
material was relicensed. The excluded Plotly HTML remains excluded.

Final local checks: exact manifest/disk-file match; no symlinks or excluded
artifacts; no detected token/private-key/personal-contact/local-path signatures;
all local documentation/image links resolve; complete MIT clauses and correct
copyright holder; CC BY scope/attribution/legal-code links present; original
source/data hashes and original Git state preserved. The sole intentionally public
personal identifier is the owner's approved copyright name. No new builds,
model runs, business calculations, dependency installs or service operations were
needed for this license-only change. Prior build/smoke results above remain
historical verification of the unchanged source.

**READY FOR FIRST COMMIT, pending the owner's explicit commit authorization.**
This status does not authorize staging, committing, pushing or creating a public
GitHub repository. The fresh repository remains empty and has no remote.
Known bundle-size/dependency-lock and historical simulation-provenance limitations
are disclosed; they are not silently treated as resolved by licensing.

## New repository workflow — not executed

Licensing is approved and the final scan is complete. After separate explicit
commit authorization, from this independent directory:

```sh
git status --short
git --literal-pathspecs add --pathspec-from-file=docs/release/PUBLICATION_FILES.txt
git diff --cached --name-status
git diff --cached --check
git diff --cached --stat
# Review staged contents and author identity before a separately approved commit.
```

Do not reuse/push development history or run original-repository index-removal
commands. No commit, remote configuration, GitHub repository creation or push was
performed. Stop after preparation and wait for owner instructions.
