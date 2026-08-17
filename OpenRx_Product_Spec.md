# OpenRx — Product Specification
**Version:** 0.1 | **Program:** UPenn MASCS SPARC | **Sprint Week:** 2 of 12  
**Team:** Rui Guan · Mitesh · Priyal · Fan

---

## 1. Problem Statement

Patients with multiple chronic conditions are prescribed complex medication regimens across different providers and years. This leads to **polypharmacy** — a growing clinical problem that increases risk of:

- Duplicate therapies (two drugs with identical mechanisms)
- Drug-drug interactions (some dangerous, many preventable)
- Unnecessarily high out-of-pocket costs
- Pill burden and medication fatigue leading to non-adherence
- Confusion when no single provider has a complete view of the patient's full medication list

OpenRx addresses this by giving both patients and practitioners a structured, evidence-backed way to review and optimize an existing medication regimen — **without replacing clinical judgment**.

---

## 2. Users

### Primary Users
**Patients with complex medication regimens** — typically managing 3+ chronic conditions with 5+ daily medications, often on Medicaid or Medicare (PA, NY, MA scope for MVP). May have limited health literacy; need plain-language explanations.

### Secondary Users
**Healthcare practitioners** (PCPs, pharmacists, care coordinators) — want a quick cross-check tool before reviewing patient cases. Expect clinical rigor and source citations.

---

## 3. Core Value Propositions

| Dimension | What OpenRx Delivers |
|---|---|
| **Safety** | Flag drug-drug interactions, contraindications, duplicate therapies |
| **Affordability** | Identify therapeutically equivalent alternatives at lower cost under patient's insurance |
| **Simplicity** | Suggest combination pills (2-in-1, 3-in-1) and regimen simplification to reduce pill burden |
| **Transparency** | Every recommendation backed by citations and confidence levels |

---

## 4. MVP Scope

### In Scope (12-week deliverable)
- PDF upload of medication list + insurance info
- Medication name normalization (brand → generic via RxNorm)
- Drug interaction and contraindication checking
- Evidence-based guideline validation for common conditions (heart failure, hypertension, diabetes)
- Cost alternative generation against Medicaid formularies (PA, NY, MA) + common private plans
- Deterministic optimization scoring across safety, cost, and pill burden
- Claude-generated patient-facing recommendation report (7 output types)
- PostgreSQL storage of patient profile + recommendation history
- React web frontend with upload and results display
- Basic user authentication

### Out of Scope (MVP)
- Real-time pharmacy copay queries (no live PBM API access)
- Prescribing or e-prescribing to pharmacies
- Diagnosis or clinical decision support beyond medication review
- Wearable / EHR integration
- Mobile app
- HIPAA compliance infrastructure (demo only — no real patient data)
- Clinician review verification workflow (post-MVP)
- Pharmacogenomics (CPIC/PharmGKB) — too complex for MVP

---

## 5. System Architecture Overview

See `OpenRx_UML.html` for full component, sequence, and ERD diagrams.

**Pipeline (sequential with one parallel step):**

```
User Input (PDF + Insurance)
     ↓
Input Processing (OCR + Image Parser)
     ↓
Normalization Layer (RxNorm → JSON Metadata)
     ↓
[PARALLEL] Clinical Safety + Evidence Layer
     → DailyMed, OpenFDA, DrugBank*, PubMed
     ↓
Cost / Formulary Layer
     → CMS Formularies, GoodRx*
     ↓
Optimization Engine (Deterministic Weighted Scoring)
     ↓
LLM Reasoning Layer (Claude primary → ChatGPT → Gemini)
     ↓
Patient-Facing Recommendation Report
```

_* Flagged: see API concerns in Section 8._

---

## 6. Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| Frontend | React | Vite SPA served by FastAPI |
| Backend | Python FastAPI | REST API |
| Database | PostgreSQL | Supabase or Railway for dev |
| LLM Primary | Claude API (Anthropic) | claude-sonnet-4-6 recommended |
| LLM Fallback 1 | OpenAI ChatGPT | API key required |
| LLM Fallback 2 | Google Gemini | Tertiary fallback |
| Deployment | Render | Docker: FastAPI + built Vite SPA |
| Auth | Supabase Auth or simple JWT | Basic for demo |
| OCR | Claude Vision or Tesseract | For PDF/image parsing |

---

## 7. Pipeline Layer Descriptions

### Layer 1: Input Processing
- Accepts PDF prescription uploads and medication bottle images
- OCR extracts: medication name, dosage, frequency, prescriber
- Also extracts: patient demographics (age, weight, gender), conditions, allergies, insurance info
- Visual: pill identification from tablet markings via RxIMAGE

### Layer 2: Normalization
- Converts all drug names (brand → generic) using RxNorm
- Resolves: active ingredients, dosage form, strength, drug class
- Output: unified JSON metadata object (central data structure for all downstream layers)

### Layer 3: Clinical Safety + Evidence (Combined, Parallel APIs)
- **Safety sub-function:** drug-drug interactions, contraindications, duplicate therapy detection, allergy conflicts
- **Evidence sub-function:** validates medication appropriateness for patient conditions against clinical guidelines (e.g., "four pillars of heart failure"), identifies combination opportunities
- Runs in parallel against the normalized JSON
- Sources: DailyMed, OpenFDA, DrugBank, PubMed

### Layer 4: Cost / Formulary
- Runs after clinical layer completes (only evaluate cost for clinically viable alternatives)
- Cross-checks candidate medications against patient's insurance formulary
- Outputs: tier classification, estimated copay, preferred/non-preferred status
- Scope limited to PA/NY/MA Medicaid + Aetna PPO for MVP

### Layer 5: Optimization Engine
- Deterministic scoring algorithm (no LLM involvement)
- Scoring formula (pending finalization): `Score = 0.5×Safety + 0.25×Cost + 0.25×PillBurden`
- Ranks candidate medication combinations across all dimensions
- Outputs structured ranked list to LLM layer

### Layer 6: LLM Reasoning
- Receives structured ranked output from optimization engine
- Generates 7 output components:
  1. Drug interaction warnings
  2. Optimization summary
  3. Low-cost alternatives (with insurance tier info)
  4. Questions to ask your physician
  5. Evidence citations (Perplexity-style inline references)
  6. Confidence levels per recommendation
  7. Additional recommendations (pill combinations, adherence tips)
- Uses Claude's instruction-following capabilities with a carefully engineered system prompt
- Fallback: raw ranked table if LLM layer fails

---

## 8. API Inventory & Storage Strategy

| API | Layer | Data Retrieved | Storage |
|---|---|---|---|
| RxIMAGE | Input | Pill ID from image markings | Query on demand |
| RxNorm | Normalization | Generic name, RxCUI, drug class, ingredients | Cache 30 days |
| DailyMed | Safety | FDA drug labels, contraindications, black box warnings | Cache 7 days |
| OpenFDA | Safety | Adverse event reports, drug interaction data | Cache 7 days |
| DrugBank ⚠ | Safety | Structured drug-drug interaction database | Cache 30 days |
| PubMed | Evidence | Clinical literature abstracts + PMIDs | Cache 90 days |
| ClinicalTrials.gov | Evidence | Active trials for conditions (low priority) | Cache 90 days |
| GoodRx ⚠ | Cost | Retail medication pricing | Query on demand |
| CMS Formularies | Cost | Medicare/Medicaid formulary + tier data | Store permanently (update monthly) |

### ⚠ API Concerns — Action Required

**DrugBank:** Full drug interaction database requires a paid commercial license or an academic institution license. Team should confirm if Penn has an academic license (check via Penn Libraries), or plan to rely primarily on OpenFDA + DailyMed for interaction data. DrugBank free tier is rate-limited and incomplete.

**GoodRx:** GoodRx does **not** have a free public API. Options for MVP:
- **Option A (Recommended):** Use CMS Medicare Part D drug pricing files (free, downloadable) for cost comparisons — sufficient to demonstrate the concept
- **Option B:** Use Medicaid Drug Rebate Program data (CMS, free CSV) for Medicaid-covered patients
- **Option C:** Manually curate pricing for 50–100 common drugs as a static dataset for the demo
- **Option D (Post-MVP):** Apply for GoodRx Healthcare Provider API access

---

## 9. Database Schema (Core Tables)

### Permanent Storage (User-owned data)
```sql
users           (user_id, email, role, created_at)
insurance_profiles ★ (insurance_id, user_id, company, plan_type, state, plan_id)
medication_profiles (medication_id, user_id, rxnorm_id, generic_name, dosage, frequency, route, form)
conditions      (condition_id, user_id, diagnosis, icd10_code)
allergies       (allergy_id, user_id, allergen, reaction_type)
lab_values ★    (lab_id, user_id, session_id, lab_name, value, unit, measured_at)
```

### Per-Analysis (Session-scoped)
```sql
analysis_sessions ★ (session_id, user_id, created_at, status, input_snapshot jsonb)
recommendations (rec_id, session_id, user_id, recommendation_text, confidence_score,
                 safety_score, cost_score, burden_score, created_at)
cost_comparisons ★ (cost_id, session_id, medication, alternative, estimated_cost,
                    insurance_tier, formulary_status)
```

### Cache & Audit
```sql
evidence_cache  (citation_id, source, pmid, summary, embedding vector, cached_at, expires_at)
audit_logs      (log_id, user_id, action, payload jsonb, created_at)
```

_★ = additions recommended beyond original task doc_

**Key design decision:** The `analysis_sessions` table is critical. Every time a user submits their medication list for review, that creates a session. All recommendations, lab values, and cost comparisons link to that session. Without it, you cannot rebuild "what was the state of their medications when recommendation X was given" — which you'll need for the audit trail.

---

## 10. Output Specification (Report Components)

The final patient-facing report contains:

1. **⚠ Interaction Alerts** — flagged drug pairs with severity level (major/moderate/minor) + source
2. **📋 Optimization Summary** — current regimen assessment and overall recommendation
3. **💊 Simpler Alternatives** — combination pills or equivalent alternatives to reduce pill count
4. **💰 Cost Alternatives** — lower-cost therapeutically equivalent options under patient's insurance
5. **❓ Questions for Your Doctor** — patient-friendly questions to raise at next appointment
6. **📚 Evidence Citations** — inline references (Perplexity-style) linking claims to PubMed/DailyMed
7. **📊 Confidence Levels** — per-recommendation confidence score with brief rationale

---

## 11. Non-Functional Requirements

| Requirement | Target |
|---|---|
| Response latency | < 30 seconds end-to-end for ≤ 20 medications |
| LLM hallucination mitigation | Claude only processes pre-validated structured data from pipeline; no raw drug queries |
| Auditability | Every recommendation traceable to source API + citation |
| Disclaimer | All output must include: "This is not medical advice. Consult your physician before making changes." |
| Privacy | No real patient PII in demo; mock data only for SPARC submission |
| Graceful fallback | If LLM fails, return raw ranked table; if any API fails, log error and continue with available data |

---

## 12. Open Questions & Risks

| # | Question | Owner | Priority |
|---|---|---|---|
| 1 | How to get medication pricing without GoodRx API? | Rui + Mitesh | 🔴 High |
| 2 | Does Penn have DrugBank academic license? | Rui | 🔴 High |
| 3 | What is the exact optimization scoring formula and weights? | Mitesh | 🟡 Medium |
| 4 | How does evidence layer query clinical guidelines — structured text or PubMed search? | Team | 🟡 Medium |
| 5 | JSON append vs. merge strategy across pipeline layers | Priyal + Fan | 🟡 Medium |
| 6 | LLM output format when fallback triggers (raw table structure) | Rui | 🟢 Low |
| 7 | Should CPIC/PharmGKB be included in MVP or deferred? | Team | 🟢 Low |

---

## 13. Team Assignments (Current Week)

| Member | Focus | Deliverable |
|---|---|---|
| **Rui + Mitesh** | Database schema + API integration | PostgreSQL schema, API data shape documentation |
| **Priyal + Fan** | Input processing + normalization | PDF parser, RxNorm integration, JSON metadata output |
| **Mitesh (solo)** | Optimization engine research | Scoring formula proposal, algorithm research |
| **Rui** | Architecture documentation | UML diagrams, product spec (this document) |

---

## 14. 12-Week Timeline

| Weeks | Phase | Focus |
|---|---|---|
| 1–2 | Planning | Architecture, requirements, UX flows, API research |
| 3–4 | Data + Schema | API integration, PostgreSQL schema, normalization layer |
| 5–8 | Core Development | Clinical layer, cost layer, optimization engine, LLM integration |
| 9 | Integration Testing | End-to-end flow validation with mock patient scenarios |
| 10–11 | Bug Fixes | Edge cases, error handling, fallback behavior |
| 12 | Polish + Demo | UI refinement, documentation, SPARC presentation |

---

## 15. Definition of Done (MVP)

A working demo that can:
1. Accept a PDF medication list with at least 5 medications
2. Normalize all drug names and identify ≥ 1 interaction or duplicate therapy
3. Suggest at least 1 lower-cost alternative matched to insurance formulary
4. Generate a patient-facing report with citations and confidence scores
5. Store the session and allow the user to view recommendation history
6. Run end-to-end in < 30 seconds
