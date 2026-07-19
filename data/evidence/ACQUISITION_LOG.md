# Evidence acquisition log

Authorized acquisition attempts only. 403 / paywall / HTML-portal targets are recorded and **not** retried with scrapers.

## 2026-07-18T02:28:26Z
### Tier 4 official PDF run
- **acquired** `cdc_opioid_mmwr_2022` ← `https://www.cdc.gov/mmwr/volumes/71/rr/pdfs/rr7103a1-H.pdf` → `data/evidence/pain/cdc_opioid/prescribing_opioids_clinical_practice_guideline_2022`
- **acquired** `uspstf_breast_cancer_bulletin_2024` ← `https://www.uspreventiveservicestaskforce.org/uspstf/sites/default/files/file/supporting_documents/breast-cancer-screening-final-rec-bulletin.pdf` → `data/evidence/preventive/uspstf/breast_cancer_screening_final_rec_bulletin_2024_04`
- **acquired** `choosing_wisely_five_questions` ← `https://www.choosingwisely.org/files/5-Questions_ENG.pdf` → `data/evidence/medication_optimization/choosing_wisely/five_questions_eng_2016`
- **skipped** `ags_beers` — No free public official PDF URL; use Tier 6 manual_upload

### Notes
- CPIC remains Tier 1 API (`cpic_api` / `scripts/sync_cpic.py`) — not duplicated as Tier 4 PDF scrape.
- ACC/AHA/ESC/NCCN and most society portals still need licensed access or Tier 6 manual upload of authorized PDFs. Do not mass-download society libraries or scrape HTML hubs.
