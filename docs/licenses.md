# License agreements (local index)

OpenRx stores **signed or authorized license documents locally** under `Licenses/` at the repository root. That folder is **gitignored** — PDFs and org-specific agreements are not pushed to GitHub.

This page is the tracked catalog: what is stored locally, official source links, and how OpenRx uses each source.

To add a new agreement: place files under `Licenses/<source>/`, then add a row to the table below and reference the path from evidence metadata (`license_file` in ingest sidecars or `acquisition` blocks in `meta.json`).

---

## Active licenses

| Source | Local path | Official / contact | OpenRx usage | Compliance notes |
|--------|------------|-------------------|--------------|------------------|
| **USPSTF Prevention TaskForce API** | `Licenses/USPSTF Prevention Taskforce/` | [API README](https://data.uspreventiveservicestaskforce.org/README.md), [instructions PDF](https://www.uspreventiveservicestaskforce.org/files/preventiontaskforce_data_api_wi_wlink.pdf), [copyright notice](https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice), key requests: `uspstfpda@ahrq.gov` | Tier 1 JSON sync (`scripts/sync_uspstf.py`), client-side filter (`backend/services/evidence/uspstf_api.py`), clinician Mission Control + patient report UI (`frontend/src/lib/uspstfPreventiveCare.js`) | Authorized API key in `.env` only (`OPENRX_USPSTF_API_KEY`). Cache under `data/evidence/preventive/uspstf/prevention_taskforce_api/`. **Run sync on every review-serving environment** before expecting UI recommendations. Reproduce recommendation text verbatim; cite USPSTF/AHRQ. Refresh via ETag/Last-Modified (~weekly). US audience. Notify USPSTF when integration is live. |
| **SNOMED CT (affiliate)** | `Licenses/SNOMED CT® AFFILIATE LICENSE AGREEMENT.pdf` | [SNOMED International licensing](https://www.snomed.org/snomed-ct/get-snomed) | Not yet wired in code (planned normalized-code matching per migration docs) | Keep affiliate agreement local. Do not redistribute SNOMED content without meeting affiliate terms. |

### USPSTF local files

| File | Description |
|------|-------------|
| `README.md` | Local copy of the public API README (source URL in file header) |
| `preventiontaskforce_data_api_wi_wlink.pdf` | AHRQ Prevention TaskForce API instructions for use |

### Connector registry

USPSTF API connector: `uspstf_prevention_taskforce_api` in `data/reference/evidence_acquisition/source_connectors.json`.

---

## Related docs

- [Evidence acquisition](./evidence_acquisition.md) — tier model and `Licenses/` storage contract
- [Architecture](./architecture.md) — evidence vs knowledge vs license layout
- USPSTF cache operator notes: `data/evidence/preventive/uspstf/prevention_taskforce_api/README.md`
