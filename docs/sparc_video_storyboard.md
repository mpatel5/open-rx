# OpenRx — SPARC Video Demonstration Storyboard (Skeleton v1)

**Format:** 15:00 MP4 · screen recording + voiceover · slate cards between acts
**Split:** ~50% story/product · ~50% technical build
**Status:** high-level skeleton for approval — detailed shot list, narration script, and slide copy come next.

---

## Time budget at a glance

| # | Scene | In | Dur | SPARC checkbox |
|---|-------|-----|-----|----------------|
| 1 | Title slate & team | 0:00 | 0:40 | Team member names |
| 2 | The problem (NYT hook) | 0:40 | 1:20 | Problem addressed |
| 3 | What OpenRx is + intended outcomes | 2:00 | 0:40 | Project name, outcomes |
| 4 | **Persona A — Margaret, 78** | 2:40 | 2:05 | Walk through deliverable / UX |
| 5 | **Persona B — Marcus, 34 (guest)** | 4:45 | 1:15 | Walk through deliverable / UX |
| 6 | **Persona C — Clinician portal** | 6:00 | 1:20 | Walk through deliverable / UX |
| 7 | UI/UX design rationale | 7:20 | 0:45 | Design choices |
| 8 | Architecture, data & code | 8:05 | 2:35 | How you made it / back end |
| 9 | Testing strategy | 10:40 | 1:00 | Testing strategy |
| 10 | Phases of completion + major bugs | 11:40 | 1:00 | Phases, bugs, workarounds |
| 11 | Tech stack, new skills, resources | 12:40 | 1:00 | New skills, technology, resources |
| 12 | Collaboration & communication | 13:40 | 0:40 | Collaboration + comms methods |
| 13 | Do differently + next 4 months + close | 14:20 | 0:40 | Reflection, roadmap |
| | **Total** | | **15:00** | |

---

## ACT I — THE PROBLEM (0:00 – 2:40)

### Scene 1 · Title slate & team — 0:40
- **On screen:** OpenRx wordmark, tagline *"FDA-grounded answers about your medications."* Then team card.
- **Beat:** Name the project, name every team member and their role.
- **Placeholder:** `[Name — Role]` × N — *pending your reply.*

### Scene 2 · The problem — 1:20
- **On screen:** NYT headline (Jul 22, 2026 — ChatGPT health lawsuit) → cut to a generic chatbot confidently answering a drug question → cut to a real 11-page DailyMed label PDF, scrolled fast.
- **Beat, three moves:**
  1. People *are* asking AI about their medications. The lawsuit shows the stakes when a general-purpose model hallucinates.
  2. The alternative — reading the actual FDA label — is 40 pages of pharmacokinetics no patient can parse.
  3. Meanwhile the structural problem: fragmented care. 5 prescribers, 3 pharmacies, 2 insurance changes, nobody holds the whole list.
- **Landing line:** *"The information exists and it's authoritative. It's just unreadable, and no one is checking the list as a whole."*

### Scene 3 · What OpenRx is + intended outcomes — 0:40
- **On screen:** one diagram — `FDA/authoritative sources → deterministic clinical engine → plain-language explanation`, with the LLM box drawn **outside** the evidence path.
- **Beat:** OpenRx is a medication safety and optimization engine. Every clinical claim traces to DailyMed, openFDA, RxNorm, MotherToBaby/LactMed, CPIC, society guidelines, or the Cost Plus catalog. **The LLM never sources a fact — it only rewrites a sourced finding into readable English.** This is the thesis of the whole project; state it once, clearly, here.
- **Intended outcomes:** fewer unsafe combinations reaching the patient; fewer redundant meds; lower out-of-pocket cost; a printable artifact the patient can hand to a doctor.

---

## ACT II — THE PRODUCT (2:40 – 8:05)

> Narrative rule for this act: **auth is shown, never explained.** Guest mode, registration, and login appear as natural steps inside the three stories rather than as a separate "here's our auth" segment.

### Scene 4 · Persona A — Margaret, 78 — 2:05
*The polypharmacy case. Demo case: `examples/demo_inputs/test_polypharmacy.txt`.*

- **Setup (0:15):** 20 medications, 5 prescribers who've never spoken, two moves and an insurance change. She has a shoebox of bottles and no idea what's still active.
- **Flow (1:20):**
  - Lands on the patient home → picks *"Review all my medications"*
  - **Conversational intake** — DailyMed-backed autocomplete resolves brand/generic and dose form as she types; adaptive follow-ups only ask what's clinically needed (allergy detail, kidney function, pregnancy status skipped by age).
  - **Auth beat #1:** she starts as a guest, then registers mid-flow to save the list — *"Guest first, account only when there's something worth keeping."*
  - **Findings, ranked:** interaction (anticoagulant + NSAID) · duplicate therapy (two statins) · Beers/geriatric flag · deprescribing candidate. Each card shows **domain · source** provenance and links to the label.
  - **Cost:** Cost Plus lookup on her three most expensive meds → cheaper equivalent with the actual cash price and days supply.
- **Two exits (0:30):** **Print** the handout for her upcoming rheumatology visit, *or* **send to a clinician** for review.
- **Line:** *"She never read a label. She read four sentences, and every one of them has a citation."*

### Scene 5 · Persona B — Marcus, 34 — 1:15
*The escalation case. Pure guest mode.*

- **Setup (0:15):** Warehouse job, chronic back pain, three painkillers from two urgent-care visits. He just wants to know if it's okay to take them together.
- **Flow (0:45):**
  - **Auth beat #2:** never signs up. Guest mode, no account, no stored PHI.
  - Picks *"I have a question about a medication"* → short intake.
  - OpenRx returns the safety finding **and** a dependency-risk escalation: cumulative opioid exposure at his dose/duration crosses a threshold. Not a diagnosis — a routed action.
  - The card doesn't just warn. It **offers a clinician**: matched from the verified clinician directory, one tap to send his case for review.
- **Beat (0:15):** This is the difference from a chatbot. A chatbot answers and stops. OpenRx knows when the right answer is *"a human needs to see this"* and builds the bridge.

### Scene 6 · Persona C — The clinician portal — 1:20
- **Auth beat #3 (0:20):** clinician registers → **NPI verification against the NPPES registry** → email confirmation → login. Show the NPI gate rejecting an invalid number. *"Patients get in with one tap. Clinicians have to prove who they are."*
- **Flow (0:45):**
  - Portal inbox: Margaret's review and Marcus's escalation both waiting, triaged by severity.
  - Opens Marcus's case → **professional view**: full finding set with evidence excerpts, audit metadata (which rule fired, which patient facts triggered it, frozen evidence snapshot), not the patient-facing plain-language version.
  - **Request more information** — clinician fires a structured follow-up question back to the patient; it lands in Marcus's thread.
  - **Clinical note** — generates a pharmacist-SOAP / physician-SOAP note from the finding set; LLM polish streams in, clinician edits before signing.
- **Line (0:15):** *"Same engine, two audiences. The patient sees plain language; the clinician sees the audit trail."*

### Scene 7 · UI/UX design rationale — 0:45
- **On screen:** side-by-side of an early form-based intake vs. today's conversational intake; the finding card anatomy annotated.
- **Beats (pick 4, one line each):**
  - **Conversation over forms** — a 40-field medical form is a wall. Progressive disclosure asks one thing at a time and stops asking when it has enough.
  - **Chips over free text** — structured answers where structure matters (allergy severity, dose form), free text only where it doesn't. Kills the parsing ambiguity at the source.
  - **Calm severity** — no red-alert theater. Rank findings, lead with the actionable one, keep provenance visible but quiet.
  - **Print as a first-class output** — the highest-value artifact for an elderly patient is paper she can hand to her doctor, not a dashboard she'll never revisit.
  - **Two rendering modes from one finding object** — patient view and clinician view are the same data, different presentation layer.

---

## ACT III — THE BUILD (8:05 – 11:40)

### Scene 8 · Architecture, data & code — 2:35

**8a · Four pillars (0:30)** — the diagram from `docs/architecture.md`:
`Evidence Acquisition → Evidence Retrieval (hybrid RAG) → Deterministic Clinical Engine → LLM Communication Layer`
The load-bearing principle: *acquiring* evidence, *retrieving* it, *computing* on it, and *explaining* it are four separate jobs and never blur.

**8b · Data pipeline & database (0:40)**
- **Acquisition tiers** — 1 official API → 2 official bulk → 3 PMC XML → 4 official PDF via society portals → 5 licensed API → 6 manual upload. *"Always ask what the best* authorized *path is, never how to bypass a 403."*
- **Sources wired:** DailyMed (bulk SPL + API), openFDA, RxNorm, MedlinePlus, MotherToBaby, LactMed, CPIC, NPPES, Cost Plus Drugs.
- **Storage:** 9 purpose-built SQLite databases (RxNorm cache, DailyMed cache, openFDA cache, guideline RAG index, dose rules, references, Cost Plus catalog, MedlinePlus, MotherToBaby) + a **30-domain partitioned evidence store** (`data/evidence/` — cardiology, nephrology, pregnancy, pain, oncology…).
- **Schema beat:** show the canonical **`Finding`** envelope — every finding carries `evidence_domain`, `evidence_source`, document/version/URL, `rule_id`, `engine`, `patient_context_used`, and a frozen `evidence_snapshot`. *"Nothing reaches the user that can't say where it came from."*

**8c · Backend layers & API (0:35)**
- FastAPI, 17 endpoints — analyze, adaptive intake, autocomplete, Cost Plus options, NPI verify, note generation, streaming assistant.
- Request flow: `execute_pipeline()` → input parsing (PDF / OCR / LLM extraction) → RxNorm normalization → domain engines (safety, dosing, optimization, reproductive, cost) → `emit_finding()` → evidence validation → ranking → explainability → audit → report assembly → public view.
- Same pipeline serves the CLI (`run.py`) and the API. One engine, three front doors.

**8d · The RAG implementation (0:30)**
- Condition-routed, **not** one undifferentiated vector blob: `condition_router` → embed query → cosine search over sentence-transformers embeddings → metadata filter by route → topic gating → optimizer enrichment.
- Retrieval is scoped `domain → organization → version → section → vectors`, and every retrieval logs its metrics (route, chunks retrieved, chunks used, similarity scores, index version) into the finding's audit block.
- Offline index build: `scripts/build_guideline_index.py` → crawler → chunker → embedder → `openrx_guidelines.db`.

**8e · Where the LLM is — and isn't (0:20)** ← *the segment to nail*
- **Used for:** unstructured input extraction (turning a scanned med list into structured entries), rewriting a sourced finding into 6th-grade-reading-level English, and polishing a clinical note draft.
- **Never used for:** deciding whether an interaction exists, what the dose should be, whether a drug is contraindicated, or what a guideline says. Those are deterministic engine outputs over authoritative data.
- **Proof shot:** kill the `GROQ_API_KEY` and re-run the analysis — findings still emit, identically. Only the prose degrades. *"If the LLM disappears, the clinical answer doesn't change."*

**8f · Additional technical detail to showcase (0:00 — fold into above)**
Candidates, pick 2–3 for the final cut: response caching layer + cache warm-up · offline-safe CI · streaming SSE responses for note polish and assistant · RxNorm disambiguation when a name maps to multiple concepts · sig parser for free-text directions · calculation engine (eGFR, Child-Pugh, mg/kg, weight-based) as a shared service · adaptive trigger engine that decides which follow-up questions to ask.

### Scene 9 · Testing strategy — 1:00
- **The numbers:** 713 test functions across 106 test files; ~18.5k lines of test code against ~57.6k lines of backend — roughly 1:3.
- **Four layers:**
  1. **Unit** — parsers, calculators, normalizers, individual rule engines.
  2. **Clinical validation harness** (`tests/validation/`) — structured patient scenarios with *behavioral* assertions: missing labs, conflicting labs, dialysis, polypharmacy, pregnancy-unknown. Not "does it return 200" — *"does it reach the clinically correct conclusion."*
  3. **Evidence & provenance tests** — every emitted finding must carry valid evidence; provenance inference is tested per domain; curated catalogs are validated against a register.
  4. **Frontend unit tests** — Node's built-in test runner over intake form logic, cost forms, autocomplete, progress state.
- **Offline-first CI:** every external source is stubbed so the suite runs with no network. Show the GitHub Actions run.
- **Honest beat:** what we *don't* have yet — end-to-end browser tests, and no clinical expert has formally reviewed the finding set. Name it; the rubric rewards honesty.

---

## ACT IV — PROCESS & REFLECTION (11:40 – 15:00)

### Scene 10 · Phases + major bugs — 1:00
- **Phases (0:30):** ① CLI + core safety engines → ② evidence layer & modular service refactor → ③ guideline RAG pipeline → ④ FastAPI + React conversational UI → ⑤ cost optimization & Cost Plus integration → ⑥ clinician auth, portal & structured intake. Show the git graph.
- **Bugs, 2–3 with real specifics (0:30):** *needs your input — candidates visible in commit history:*
  - CI collapsed when the guideline crawler's deps and live network calls hit the runner → fixed by installing crawler deps separately and making Cost Plus / pregnancy sources offline-stubbed.
  - Local DailyMed SPL bulk DB (too large to commit) meant autocomplete was empty for anyone but the original dev → added a live DailyMed search fallback.
  - Cost Plus lookup missed drugs whose names embed the strength → fixed the parser and surfaced days-supply when quantity isn't collected.
  - `[your worst bug — the one that actually cost you a weekend]`

### Scene 11 · Tech stack, new skills, resources — 1:00
- **Stack:** Python 3.12 · FastAPI · Pydantic · SQLite · sentence-transformers · Groq · React 19 · Vite · Tesseract OCR · PyMuPDF · pytest · GitHub Actions.
- **Firsts (flag explicitly — the rubric asks):** `[which of these were genuinely new to each of you?]` Candidates: building a RAG pipeline from scratch rather than off-the-shelf · embedding models & vector similarity · designing an evidence-provenance data model · FastAPI streaming responses · OCR/PDF extraction · working against federal health APIs.
- **Resources:** DailyMed / openFDA / RxNorm / NPPES API docs · Cost Plus Drugs catalog · AGS Beers Criteria · STOPP/START · ADA Standards of Care · MotherToBaby & LactMed · CPIC guidelines · sentence-transformers docs · `[courses, mentors, TAs, AI coding tools]`.

### Scene 12 · Collaboration & communication — 0:40
- **Collaboration:** feature-branch workflow (`feature/evidence-rag`, `feature/clinician-auth`, `feature/guest-first-patient`, `fan/ui-polish`) → PRs → review → merge to main; CI gating every PR; a written architecture contract in `docs/architecture.md` that anyone could code against without a meeting.
- **Communication:** `[your actual channels — Slack/Discord? standups? how often? how did you split ownership and unblock each other?]`

### Scene 13 · Do differently + next 4 months + close — 0:40
- **Differently (0:15):** *strongest honest candidates* — commit to the evidence-provenance model on day one instead of retrofitting it over curated JSON catalogs; get a pharmacist reviewing findings from week one rather than at the end; keep the curated-catalog vs. authoritative-source boundary clean from the start instead of migrating it in phases.
- **Four more months (0:15):** finish the Phase 1→4 migration (retire curated catalogs as clinical evidence, keep them as triggers only) · pharmacogenomics as a first-class domain engine · real clinical validation study with licensed pharmacists · EHR/FHIR ingestion so the med list arrives complete · deploy beyond localhost.
- **Close (0:10):** callback to the NYT opening. *"People are going to ask AI about their medications either way. The question is whether the answer has a citation."* End card.

---

## Appendix A — Build list before filming

Scenes 5 and 6 depend on features that don't exist in the repo today. Ship these first or the demo can't be recorded as written:

| # | Feature | Needed for | Notes |
|---|---------|-----------|-------|
| 1 | **Patient → clinician submission** | Scene 4 exit, Scene 5 escalation | No submit path exists today. Needs an endpoint + a case record. |
| 2 | **Clinician inbox / case queue** | Scene 6 | ProviderHome currently has no inbox. Needs list + detail view, severity triage. |
| 3 | **Clinician → patient info request** | Scene 6 | Structured follow-up question routed back into the patient thread. |
| 4 | **Opioid / dependency-risk engine** | Scene 5 | No MME or dependency-risk rule today. Needs a real threshold from an authoritative source (CDC opioid guideline), not a heuristic. |
| 5 | **Clinician directory matching** | Scene 5 escalation | "Connect me to a clinician" needs registered clinicians to match against. |
| 6 | **Branch integration** | All of Act II | clinician-auth + dynamic-form + guest-first + ui-polish must land on one build. **Still undecided — biggest schedule risk.** |

---

## Appendix B — Open questions for you

1. **Team member names and roles** — needed for Scene 1 and Scene 12.
2. **Communication methods** — Scene 12 is a rubric checkbox and I have nothing real to write.
3. **The worst bug** — Scene 10 lands much harder with one story told properly than three told briefly. Which one actually hurt?
4. **What was new to whom** — Scene 11 explicitly asks you to call out firsts.
5. **Persona names** — Margaret and Marcus are my placeholders. Note: your demo fixtures are "Mary Smith, 78" and "Angela Torres, 68." Reuse a fixture, or record fresh data?
6. **Recording approach** — live screen capture with voiceover, or pre-recorded clips cut together with a scripted VO? Affects how tightly I write the next draft.

---

*Next step on approval: expand each scene into a shot-by-shot list with exact narration text, on-screen actions, slide copy, and B-roll notes.*
