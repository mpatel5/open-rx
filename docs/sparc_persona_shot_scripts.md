# OpenRx — SPARC persona shot scripts

Frame-by-frame companion to [`sparc_video_storyboard.md`](./sparc_video_storyboard.md),
covering Scenes 4–6 (the three personas), 2:40 → 7:20 of the 15-minute cut.

**Total runtime scripted here: 4:40.**

| Persona | Scene | Runtime | Frames |
|---------|-------|---------|--------|
| A · Mary Smith, 78 | 4 | 2:05 | A1–A11 |
| B · Danny Alvarez, 34 | 5 | 1:15 | B1–B7 |
| C · Dr. Chen, clinician | 6 | 1:20 | C1–C7 |

Timecodes inside each persona are **local** (0:00 = first frame of that persona).
Narration is verbatim — written at ~150 wpm, which is the pace that stays
intelligible over screen capture. Word counts are tuned to the frame duration;
if you ad-lib, you will overrun.

---

## Casting note — use the fixtures, not fresh data

The storyboard used "Margaret" and "Marcus" as placeholders. Don't record fresh
personas. Three reasons: the fixtures are already tested, the findings are
deterministic so takes are repeatable, and typing eleven medications into
autocomplete on camera is where demos die.

| Persona | Fixture | Location |
|---------|---------|----------|
| A · Mary Smith, 78 | 11 meds, penicillin allergy | `examples/demo_inputs/test_polypharmacy.txt` |
| B · Danny Alvarez, 34 | **Does not exist — must be authored** | — |
| C · John Smith, 72 (the patient Dr. Chen reviews) | K 5.7, eGFR 38, CKD 3b | `frontend/src/lib/sparcDemoCase.js` |

Your narrative said "twenty medications from five doctors." The fixture has
eleven from four. Eleven is more than enough to make the point and it's the list
the test suite asserts against — **don't inflate it on camera.** Change the
narration, not the data.

---

# PERSONA A · Mary Smith, 78

**Runtime 2:05 · Frames A1–A11**

**What this persona has to prove:** that a patient with a fragmented medication
list can get a ranked, sourced, actionable answer without reading a label — and
walk away with paper.

### Pre-flight

- [ ] Backend running with `data/db/openrx_spl_bulk.db` present, or network up for
      the DailyMed fallback. **Autocomplete failing on camera is the single most
      likely take-killer.**
- [ ] Run `scripts/warm_api_cache.py` first. Cold RxNorm/DailyMed lookups add
      seconds of dead air mid-frame.
- [ ] Patient OAuth dev bypass configured (needed for A6).
- [ ] Browser at 1440×900, zoom 110%, bookmarks bar hidden.
- [ ] Do a full dry run and note actual response latencies — if a lookup takes
      4 seconds, that frame needs 4 more seconds of script or a cut.

### Frames

---

**A1 · 0:00–0:10 (10s) — Landing**

**SCREEN:** Landing screen at rest. Hero reads *"Medication clarity, one step at
a time / OpenRx."* Hold two beats on the two role cards, then start the cursor
toward the patient card.

**VO:**
> "This is Mary. She's seventy-eight, and she takes eleven medications prescribed
> by four people who have never spoken to each other."

**NOTE:** Don't move the cursor while the first sentence lands. Let the viewer
read the tagline.

---

**A2 · 0:10–0:20 (10s) — Guest entry**

**SCREEN:** Click *"I want to understand my medicines."* Patient auth screen
appears — *"Save reviews across devices, or continue without an account."*
Cursor drifts across the Google and Apple buttons, then clicks **"Continue as a
guest."**

**VO:**
> "She doesn't have an account, and we're not going to make her create one before
> she can get an answer. Guest mode. Nothing stored, nothing to sign up for."

**NOTE:** First of three auth beats. The deliberate hover-then-ignore on the
OAuth buttons is the whole point — sign-in exists, it just isn't the toll gate.

---

**A3 · 0:20–0:30 (10s) — Intent**

**SCREEN:** Patient home. All five intent cards visible. Cursor travels down the
list slowly enough to read them, then clicks **"Review all of my medications."**

**VO:**
> "Five things a patient might actually want help with. Mary wants the big one —
> is everything I'm taking safe together, and does all of it still need to be
> there?"

---

**A4 · 0:30–0:46 (16s) — Intake and autocomplete**

**SCREEN:** Review intake form opens. Type `warf` — autocomplete drops down with
dose-form labels. Select **Warfarin 5 mg tablet.** Repeat briskly for **Aspirin
81 mg** and **Ibuprofen 400 mg.** Then hover the upload control (photos / PDF)
without clicking.

**VO:**
> "Intake is a conversation, not a forty-field form. As she types, each entry is
> resolved against the DailyMed label index — brand to generic, and the correct
> dose form. And if typing eleven medications sounds like something no
> seventy-eight-year-old will finish, she can photograph the bottles instead."

**NOTE:** Pre-type the remaining eight off-camera between takes, or cut on the
third selection. Do **not** film eleven autocomplete round-trips.

---

**A5 · 0:46–0:58 (12s) — Adaptive follow-ups**

**SCREEN:** Form advances through age, sex, condition chips. Land on the allergy
step — enter penicillin, pick a severity chip. Scroll so the viewer can see the
sequence ends without a pregnancy question.

**VO:**
> "The follow-ups are generated, not scripted. It asks about her penicillin
> allergy in structured form, because free text is where medication data goes to
> die. It never asks whether she's pregnant. She's seventy-eight — the trigger
> engine already knows."

---

**A6 · 0:58–1:06 (8s) — Register mid-flow**

**SCREEN:** Click sign-in. OAuth completes. Return to intake — **the half-filled
form is exactly as she left it.**

**VO:**
> "Now there's something worth keeping, so now we ask. She signs in, and the
> review she's halfway through survives it."

**NOTE:** Second auth beat. State preservation across sign-in is the shot — if
the form resets, this frame argues the opposite of what you want. Verify before
filming.

---

**A7 · 1:06–1:20 (14s) — Findings, ranked**

**SCREEN:** Run the review. Findings render. Hold on the top card: warfarin +
aspirin + ibuprofen bleeding risk. Don't scroll yet.

**VO:**
> "Ranked, not dumped. Top of the list — warfarin, aspirin and ibuprofen, taken
> together. Three drugs that each raise bleeding risk, from three prescribers,
> none of whom could see the other two."

**NOTE:** This is the emotional peak of Persona A. Give the card a full beat on
screen before the cursor moves.

---

**A8 · 1:20–1:32 (12s) — Provenance**

**SCREEN:** Expand the finding. Show `Medication Safety · DailyMed`, the evidence
excerpt, the source link. Click the link — DailyMed opens in a new tab — hold 1
second, close, return.

**VO:**
> "And every card says where it came from. Domain, source, and the label text
> itself. Click it and you land on the actual FDA label."

**NOTE:** ★ **The single most important twelve seconds in the video.** This is
the frame that answers the lawsuit in the opening. Rehearse the tab round-trip
until it's clean.

---

**A9 · 1:32–1:42 (10s) — The quieter findings**

**SCREEN:** Scroll to the zolpidem geriatric finding, then the deprescribing
candidates.

**VO:**
> "Further down, the less dramatic wins. Zolpidem in a woman this age is a Beers
> criteria flag — fall risk. And two of the eleven may not need to be on the list
> at all."

---

**A10 · 1:42–1:52 (10s) — Cost**

**SCREEN:** Cost flow. Pick a medication, select form / strength / pack size from
the Cost Plus catalog options, run the lookup. Price card renders with cash price
and days supply, plus a cheaper alternative.

**VO:**
> "Then cost. Real cash prices from the Cost Plus catalog, with the cheaper
> equivalent where one exists — priced at the pack size she'd actually buy."

---

**A11 · 1:52–2:05 (13s) — The two exits**

**SCREEN:** Click **Print.** Print preview opens showing the handout — header,
her filled answers, page break, findings. Hold 3 seconds. Close preview. Cursor
moves to *Send to a clinician.* **⚠ Frame ends on the send action — see risk
note.**

**VO:**
> "Two ways out. She prints it and hands it to her rheumatologist next week —
> which, for a patient this age, is the highest-value thing this product makes.
> Or she sends it to a clinician for review. That's where we go next."

**NOTE:** ⚠ *Send to a clinician* **does not exist.** See "Persona A risk" below.

### Persona A risk

| Risk | Severity | Mitigation |
|------|----------|------------|
| *Send to a clinician* is unbuilt | **Blocks A11** | Build it, or end A11 on Print alone and re-cut the last sentence to *"Or — if this needs a human — she can hand it to one. Which brings us to the other side of the product."* |
| Autocomplete empty without local SPL bulk DB | High | Confirm the DB is present, or confirm network fallback works, before the shoot |
| Cold-cache latency mid-frame | Medium | Warm the cache first; re-time frames after a dry run |

---

# PERSONA B · Danny Alvarez, 34

**Runtime 1:15 · Frames B1–B7**

> ## ⚠ Read this before scripting further
>
> **This persona cannot currently be recorded.** Two dependencies are missing:
>
> 1. **No dependency-risk engine.** There is no MME calculation, no opioid
>    threshold rule, no dependency scoring anywhere in `backend/services/`.
>    Grep returns nothing.
> 2. **No clinician escalation path.** There's no patient→clinician submission,
>    and no clinician directory to match against.
>
> There is also a *content* risk that matters more than the engineering one.
> Every other claim in this video traces to an authoritative source. If Danny's
> addiction warning is a hand-written heuristic, you have put the one
> unsourced claim in the video **directly next to the frame where you promise
> everything is sourced.** A judge who notices that has found your weakest
> point unaided.
>
> **Two options below. I recommend B-alt.**

## Option B-original — build it properly

Ship an opioid dependency-risk rule grounded in the **CDC Clinical Practice
Guideline for Prescribing Opioids for Pain (2022)**, ingested through the
existing Tier-4 acquisition path so it emits a normal `Finding` with real
provenance — same as every other card. Then the script below works as written.

**Cost:** a new evidence source, an MME calculator in the calculation engine, a
rule, tests, plus the escalation UI. This is not a weekend.

## Option B-alt — same beat, built today ✅ recommended

Keep Danny, keep the escalation, **change the finding.** He's a warehouse worker
who has accumulated overlapping CNS depressants from two urgent-care visits — a
muscle relaxant, a sedative, and something for sleep. The interaction engine
already flags CNS depressant stacking **from DailyMed label text**, which means
the card carries genuine provenance.

You lose the word "addiction." You keep everything that matters: guest mode, a
young user who isn't the polypharmacy stereotype, a finding serious enough that
the correct answer is *a human needs to see this*, and the handoff to Persona C.

**The frames below are written for B-alt.** Swap the B4 and B5 narration if you
build B-original.

### Pre-flight

- [ ] Author `examples/demo_inputs/test_cns_stack.txt` — Danny Alvarez, 34, male,
      no relevant history, three overlapping CNS depressants
- [ ] Verify the interaction engine fires on that combination and the card
      carries a DailyMed source
- [ ] Escalation UI built (shared dependency with A11)

### Frames

---

**B1 · 0:00–0:08 (8s) — Cold open, no account**

**SCREEN:** Fresh browser, cleared storage. Landing → patient card → **"Continue
as a guest."** Move fast; this is deliberately the same path as A2.

**VO:**
> "Danny is thirty-four. He loads trucks, his back hurts, and he has never once
> considered making an account for anything."

---

**B2 · 0:08–0:18 (10s) — Intent**

**SCREEN:** Intent list. Click **"I have questions about a medication."**

**VO:**
> "He isn't here for a comprehensive review. He has one question, the one
> everybody actually asks — can I take these together?"

---

**B3 · 0:18–0:30 (12s) — Minimal intake**

**SCREEN:** Short form. Enter the three medications via autocomplete. Answer two
follow-ups. Submit.

**VO:**
> "Three medications, two follow-up questions, no account, no upload. The whole
> intake is under a minute, because the alternative he was going to use takes
> about fifteen seconds and gets it wrong."

**NOTE:** That last clause is the callback to the NYT opening. Land it.

---

**B4 · 0:30–0:44 (14s) — The finding**

**SCREEN:** Result renders. Hold on the interaction card — overlapping CNS
depressants, severity, the DailyMed excerpt. Expand to show the source.

**VO:**
> "And here's what a chatbot wouldn't have told him. All three of these depress
> the central nervous system. Nobody prescribed them together, because nobody
> knew about the other two — and the warning is sitting right there in the FDA
> label for each one."

---

**B5 · 0:44–0:56 (12s) — Escalation**

**SCREEN:** Scroll to the action block. The card doesn't only warn — it surfaces
**"Send this to a clinician."** Click it. Clinician picker appears; select one.
Confirmation state.

**VO:**
> "But a warning isn't an answer, and Danny can't act on this alone. So the card
> doesn't just tell him it's a problem. It offers him a clinician, from the
> directory of people who've verified their credentials with us, and hands the
> case over."

**NOTE:** ⚠ Depends on unbuilt escalation + clinician directory.

---

**B6 · 0:56–1:06 (10s) — The thesis line**

**SCREEN:** Confirmation screen. Slow zoom or hold. No cursor movement.

**VO:**
> "This is the difference. A chatbot answers and stops. It has no idea whether it
> should have stopped. OpenRx knows when the correct output isn't information —
> it's a person."

**NOTE:** ★ Second-most-important line in the video. Silence around it. Do not
move the mouse.

---

**B7 · 1:06–1:15 (9s) — Handoff**

**SCREEN:** Danny's confirmation dissolves into the clinician sign-in screen.

**VO:**
> "He's done in four minutes and he never made an account. Now let's follow that
> case to the other side."

**NOTE:** Match-cut the transition. Danny's case appearing in Dr. Chen's queue is
the join between the two personas — don't cut to black.

---

# PERSONA C · Dr. Chen, clinician

**Runtime 1:20 · Frames C1–C7**

**What this persona has to prove:** same engine, different audience — and that
the clinician surface is a real workspace, not a demo shell.

The clinician side is now substantially richer than the storyboard assumed:
Mission Control, Patients, Patient Detail, Inbox, Tasks, Reports, Analytics,
Knowledge Sources. **The risk here is the opposite of Persona B — too much to
show in eighty seconds.** Resist the tour. Three things only: verified identity,
the professional view of a finding, and the audit trail.

### Pre-flight

- [ ] SPARC demo case (John Smith) loaded in the registry
- [ ] A valid test NPI that returns a clean NPPES match — **verify the live
      lookup works the morning of the shoot**
- [ ] Knowledge Sources populated with at least one verified source showing
      provenance
- [ ] Clinician account pre-registered; film the *sign-in*, not the signup

### Frames

---

**C1 · 0:00–0:12 (12s) — Identity**

**SCREEN:** Clinician sign-in → NPI gate. Type an invalid NPI first, show the
rejection. Then a valid one. Click **"Look up in NPPES."** Registry match card
renders with name, credential, taxonomy, location.

**VO:**
> "Clinicians don't get guest mode. This is a live lookup against the federal
> NPPES registry — name, credential, specialty, and status. Patients get in with
> one tap. Clinicians have to prove who they are."

**NOTE:** The failed lookup first is worth the two seconds. It proves the gate is
real rather than decorative.

---

**C2 · 0:12–0:22 (10s) — The workspace**

**SCREEN:** Mission Control. Metric strip, priority findings, patient panel, nav
rail. Pan once — **do not click into the other sections.**

**VO:**
> "And this isn't a demo shell. Patient registry, review states, tasks, an audit
> log, and a knowledge base the clinician can inspect. But we've got eighty
> seconds, so — three things."

**NOTE:** Naming the constraint out loud buys you permission to skip the tour.
Judges respect it more than a rushed sweep of nine screens.

---

**C3 · 0:22–0:34 (12s) — The case**

**SCREEN:** Open John Smith. Patient header, labs rail (K 5.7, eGFR 38), priority
finding card at rank 1: hyperkalemia risk.

**VO:**
> "John Smith, seventy-two, chronic kidney disease. Potassium five-point-seven,
> on an ACE inhibitor, plus a potassium supplement. That's a hard stop, and it's
> ranked first because the engine ranked it first — not because I picked it."

---

**C4 · 0:34–0:46 (12s) — Two views, one finding**

**SCREEN:** Split or quick A/B: the patient-facing rendering of a finding beside
the clinician rendering of the *same* finding — evidence excerpts, structured
criterion ID, recommendation prompt.

**VO:**
> "Here's the same finding a patient would see, and the same finding a clinician
> sees. One object, two presentation layers. The patient gets plain language. The
> clinician gets the criterion, the evidence and the reasoning."

---

**C5 · 0:46–0:58 (12s) — The audit trail**

**SCREEN:** Expand audit metadata — rule ID, engine, patient context used, frozen
evidence snapshot, retrieval metrics. Then jump to **Knowledge Sources** and open
one source's provenance / verification state.

**VO:**
> "And underneath, the part that makes it defensible. Which rule fired, which
> patient facts triggered it, a frozen snapshot of the evidence as it read that
> day, and for anything retrieved, the chunks and similarity scores. The
> clinician can audit the source list herself."

**NOTE:** ★ This is the frame that separates OpenRx from a wrapper. If a frame
has to be cut for time, **it is not this one.**

---

**C6 · 0:58–1:10 (12s) — The note**

**SCREEN:** Generate a pharmacist-SOAP note. LLM polish streams in visibly.
Clinician edits one line inline.

**VO:**
> "And the output she actually needs is a note. The structure comes from the
> findings. The language model smooths the prose — and she edits it before it
> goes anywhere, because it's her name on it, not ours."

**NOTE:** Let the streaming be visible. Then show the human edit. In that order —
it's the LLM boundary argument in a single gesture.

---

**C7 · 1:10–1:20 (10s) — Close**

**SCREEN:** Pull back to Mission Control with the case now resolved.

**VO:**
> "Same engine, two audiences, one chain of evidence running from a federal
> database to a sentence a seventy-eight-year-old can read. That's the product.
> Here's how we built it."

**NOTE:** Hands off to Scene 7 (UI/UX) then Scene 8 (architecture).

---

## Consolidated build list

Everything in the three personas that doesn't exist yet, in priority order.

| # | Item | Blocks | Notes |
|---|------|--------|-------|
| 1 | Patient → clinician submission | **A11, B5, B7** | Highest leverage — three frames and the join between two personas |
| 2 | Clinician directory + picker | B5 | Needs registered clinicians to match against |
| 3 | Danny Alvarez fixture | B1–B4 | Cheap. Do this regardless of B-original vs B-alt |
| 4 | CNS-stack finding verified on that fixture | B4 | Confirm it emits with DailyMed provenance |
| 5 | Patient/clinician side-by-side view | C4 | May be a presentation-only shot; check if it exists |
| 6 | Opioid MME + CDC 2022 source | B-original only | **Skip if choosing B-alt** |

## Recording order

Don't shoot in script order. Shoot in order of fragility:

1. **C1** — live NPPES lookup, the only frame depending on a third-party service
2. **A4** — autocomplete, the most likely take-killer
3. **A7–A8** — the finding and its provenance; the two frames the video cannot lose
4. Everything else
5. **A1, B1, C7** — the framing frames, last, once you know the tone that emerged

## Global notes

- **No cursor movement during the three ★ lines** (A8, B6, C5). Motion pulls the
  eye off the sentence that matters.
- **Record VO separately from screen capture.** Live narration while clicking
  produces both bad clicking and bad narration.
- Every frame that says "hold" means *actually hold* — dead air on a still screen
  reads as confidence; scrolling while talking reads as nerves.
