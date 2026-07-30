# ADA Standards of Care 2026 — Tier 6 Evaluation Report

**Date:** 2026-07-18  
**Scope:** ADA only (no other societies)  
**Partition:** `data/evidence/diabetes/ada/`

## Summary metrics

| Metric | Value |
|--------|------:|
| PDFs ingested | 21 |
| Clinical documents enabled for retrieval | 17 |
| Administrative documents excluded | 3 |
| Revision summaries (searchable, low priority, not for patient recs) | 1 |
| Recommendations extracted | 551 |
| Recommendations with grades | 531 |
| Extraction failures (missing evidence grade) | 20 |
| Tables / figures requiring manual review (priority §§) | 6 |
| Retrieval test pass rate | 100% (5/5) |

### Classification breakdown

| Role | Count | Retrieval | Priority |
|------|------:|-----------|----------|
| `clinical_guideline` (sections 1–17) | 17 | enabled | 100 |
| `administrative` (intro, disclosures, supplement/index) | 3 | disabled | 0 |
| `revision_summary` | 1 | enabled | 10 (`supports_patient_recommendations: false`) |

Every package `meta.json` also carries lifecycle fields: `sha256` (of `source.pdf`), `downloaded_at`, `effective_year`, `status`, `supersedes_version`, `official_source`, `permission_status`.

## Milestone check

**PASS.** For the structured renal-medication scenario *“Metformin with eGFR 24”*, deterministic retrieval returns:

| Field | Value |
|-------|-------|
| Recommendation | **9.10** |
| Section | 9 — Pharmacologic Approaches to Glycemic Treatment |
| Evidence grade | **A** |
| Journal page | **S189** |
| Package | `soc_2026_dc26s009_2026` |
| Provenance note | Metformin eGFR &lt;30 contraindication / stop rules attached from §9 narrative + Table 9.2 (not a standalone numbered metformin-only rec) |

OpenRx can therefore cite section, recommendation number, grade, page, and source package for this scenario **without** a full vector index rebuild.

## Retrieval test results

| Case | Top hit | Grade | Page | Result |
|------|---------|-------|------|--------|
| Metformin with eGFR 24 | 9.10 (§9) | A | S189 | PASS |
| SGLT2 inhibitor in diabetes with CKD | 11.7a (§11) | A | S251 | PASS |
| GLP-1 receptor agonist in diabetes with ASCVD | 9.7 (§9) | A | S189 | PASS |
| Statin therapy in an older adult with diabetes | 10.22 (§10) | B | S222 | PASS |
| Diabetes medication management during pregnancy | 15.21 (§15) | B | S326 | PASS |

CLI:

```bash
python -m backend.services.evidence.acquisition.ada_soc_retrieve --eval
python -m backend.services.evidence.acquisition.ada_soc_retrieve "Metformin with eGFR 24"
```

## Extraction quality — §§9 / 10 / 11 / 15

### What survived well

- Numbered recommendations (`N.M` / `N.Ma`) with multi-line wrap
- Evidence grades **A/B/C/E** in most recommendation bodies
- Section/subsection headings (ALL CAPS and title-case)
- Soft-hyphen word repair (`atherosclerotic`, `cotransporter`, etc.)
- Journal page markers (`S189`, `S251`, …) used for citation
- Table/figure *references* in prose (e.g. “Fig. 9.4”, “Table 11.3”)

### Known failures / limitations

| Issue | Sections | Impact |
|-------|----------|--------|
| Multi-column **Table 9.2** (drug feature matrix) column order garbled | §9 | Do **not** embed table cells as unstructured chunks; use PDF or curated table parse |
| **Figure 11.1** CKD risk heat-map exploded into short token runs | §11 | Visual only; use journal PDF for layout-sensitive content |
| Treatment algorithm figures (§9 Fig 9.3/9.4 family, §10 CVD figures) | §9–10 | Pathway graphics are not reliable as linear text |
| Soft hyphens ubiquitous (hundreds–800+/section) | all | Handled in parser join; raw `extracted.txt` still contains them |
| Multi-grade clauses in one numbered rec (e.g. 11.3 A+B, 9.11 B+C) | §9–11 | Primary grade = first clause; full list in `evidence_grades` |
| Some recs truncated by layout interruptions before grade | §9–10 | 20 corpus-wide missing grades (e.g. 9.5, 9.12, 10.28b) |
| Metformin eGFR stop/start rules are **narrative + table**, not a sole numbered rec | §9, §11 | Parser attaches dosing snippets to nearby CKD recs (flagged in `extraction_notes`) |
| §17 Advocacy has no `N.M` recommendation list | §17 | Package clinical + enabled, but 0 parsed recommendations |

### Tables / figures flagged for manual review before embedding

1. **Table 9.2** — glucose-lowering medication features (metformin eGFR contraindication lives here)
2. **Figure 9.3 / 9.4** (and related §9 algorithms) — person-centered medication pathway graphics
3. **Figure 11.1** — CKD progression / visit-frequency heat map
4. **Figure 11.2** — holistic CKD + diabetes medication icons
5. **Table 10.1** (BP / CVD related) — confirm column integrity before chunking
6. **Table 15.1 / 15.2** — pregnancy/preconception checklists

**Manual review count used above: 6.**

## Recommendation store

| Artifact | Path |
|----------|------|
| Combined JSONL | `data/evidence/diabetes/ada/recommendations/ada_2026_recommendations.jsonl` |
| Per-section JSON | `data/evidence/diabetes/ada/recommendations/ada_2026_section_XX_recommendations.json` |

Record shape includes: `id`, `organization`, `version`, `section_number`, `section_title`, `recommendation_number`, `recommendation_text`, `evidence_grade`, `evidence_grades`, `subsection_path`, `page`, `journal_page`, `source_package`, `document_role`, `rationale`, `table_refs`, `figure_refs`, `extraction_notes`.

Counts by clinical section (1–16; §17 empty):

| § | Recs | § | Recs |
|--:|-----:|--:|-----:|
| 1 | 9 | 9 | 47 |
| 2 | 44 | 10 | 61 |
| 3 | 17 | 11 | 19 |
| 4 | 14 | 12 | 32 |
| 5 | 57 | 13 | 25 |
| 6 | 24 | 14 | 84 |
| 7 | 33 | 15 | 33 |
| 8 | 31 | 16 | 21 |

## Modules & tests

| Module | Role |
|--------|------|
| `backend/services/evidence/acquisition/ada_soc_parser.py` | Classify metas, SHA256, parse recommendations, write store |
| `backend/services/evidence/acquisition/ada_soc_retrieve.py` | Deterministic/hybrid keyword retrieval + eval CLI |
| `tests/test_ada_soc_2026.py` | Classification, parse QA, 5 retrieval cases, metformin milestone |

Rebuild / reclassify:

```bash
python -m backend.services.evidence.acquisition.ada_soc_parser
python -m pytest tests/test_ada_soc_2026.py -q
```

## Before embedding / RAG indexing

1. Prefer **recommendation JSONL** (not raw `extracted.txt` blobs) as the primary clinical chunk source.
2. Exclude packages with `retrieval_enabled: false`; demote `revision_summary` (`priority` 10, no patient-specific recs).
3. Do **not** auto-embed multi-column tables / pathway figures listed above until manually curated or table-aware extraction exists.
4. Revisit the **20** missing-grade recommendations against the PDF before treating them as graded evidence.
5. Keep PDFs gitignored; commit meta + recommendations + this report + parser/retriever/tests.
6. Vector embeddings are optional next step — hybrid keyword retrieval already meets the renal metformin milestone.
