# OpenRx architecture constitution

Canonical product vision, principles, invariants, and policy-vs-implementation rules for OpenRx. Implementation phases and merge gates are documented in [phase-1a-clinical-audit.md](./phase-1a-clinical-audit.md), [phase-1-source-first-migration-plan.md](./phase-1-source-first-migration-plan.md), and [phase-1-hardcoded-clinical-removal-audit.md](./phase-1-hardcoded-clinical-removal-audit.md).

Operational pipeline details: [architecture.md](./architecture.md).

---

## Principle 3 — Source-authoritative clinical knowledge

OpenRx contains **no independently authored or independently maintained clinical knowledge**.

All clinical content — including medication-specific guidance, disease-specific guidance, contraindications, interactions, dosing, monitoring recommendations, treatment sequencing, optimization strategies, deprescribing recommendations, recommendation wording, severity interpretation, and patient education — must originate from **governed, versioned authoritative sources**.

### Authoritative clinical sources

| Source | Role |
|--------|------|
| **DailyMed** | FDA-approved prescribing information and labeling |
| **Clinical guidelines** | Versioned evidence from recognized professional societies and guideline organizations |
| **MedlinePlus** | Patient education and plain-language explanations **only** — not clinician treatment decisions |

### Application code responsibilities

Application code must **never encode clinical knowledge**. Its responsibilities are limited to:

- retrieving governed source-derived knowledge
- normalizing patient and source data
- evaluating structured criteria against patient facts
- validating provenance
- tracking versions and audit history
- detecting source conflicts
- ranking and presenting findings

Application code must **not** contain medication-specific, disease-specific, or treatment-specific rules.

Every clinician-facing finding, recommendation, severity, threshold, interaction, monitoring instruction, optimization opportunity, and patient explanation must be **traceable to governed source evidence**.

### Invariant 8 (strengthened)

The removal or deactivation of the active governed knowledge snapshot must leave OpenRx capable only of ingesting, normalizing, storing, and displaying patient information. It must **not** generate any clinical finding, recommendation, severity, priority, interaction, optimization opportunity, or clinical metric until a governed knowledge snapshot is active again.

### Source-first vs knowledge-first

Most clinical systems are **knowledge-first**: they embed thousands of manually maintained rules into the application.

OpenRx is **source-first**: the application itself contains no medical knowledge. It is a deterministic execution engine that applies governed knowledge extracted from authoritative sources to a patient's data.

Parsed and validated source-derived knowledge may be **cached** in versioned snapshots for speed. Every cached criterion must remain traceable to the exact source document, source span, version, snapshot, extraction process, and validation record.

---

## Policy vs. implementation

State durable rules as **policy**, then describe the **current implementation** separately so policy can outlive any one implementation.

### Severity from source language

*Policy:* Severity must be derived from documented source language (`sourceStrength` / `sourceLanguage` on a `StructuredCriterion`), not assigned per drug, interaction, or disease in application code.

*Implementation:* A **versioned clinical-policy snapshot** (`data/knowledge_snapshots/policy_snapshots/<id>.json`) holds the phrase-to-severity mapping. The active snapshot is referenced by `data/knowledge_snapshots/active.json` → `active_policy_snapshot_id`. Application code (`backend/services/knowledge/policy_loader.py`, `backend/services/findings/source_strength_policy.py`) **loads and executes** the snapshot only — it does not embed severity rules. Each analysis run pins `severityPolicyVersion` and `policy_snapshot_hash` on `AnalysisVersion`.

**Not acceptable:** severity regex lists, phrase tables, or rank maps in Python modules, ordinary `config.py` / env vars, or frontend components.

### Source hierarchy and conflicts

*Policy:* When authoritative sources disagree, OpenRx must not silently pick one. Expose both positions and label the conflict explicitly. The resolution hierarchy is generic — it must not become a medication-specific exception list.

*Implementation:* The same **clinical-policy snapshot** artifact defines:

- `source_hierarchy` — ordered source types (FDA labeling → guideline → additional guidance → MedlinePlus for patient education only)
- `source_conflict_policy` — `resolution: surface_conflict`, conflict label text, and prohibited behaviors (`silent_source_preference`, `per_drug_override`, etc.)

Conflict handling executes via `backend/services/findings/source_conflict_policy.py` reading the active policy snapshot. `ClinicalFinding.sourceAgreement` and `conflictNote` are populated from that policy — not from drug-pair tables in code.

**Not acceptable:** `_DEFINITIVE_CRITICAL_PAIRS`, per-drug source preference, or conflict resolution logic in `evidence_provenance.py` / `interaction_copy.py` (legacy — scheduled for removal after migration).

### Criterion lifecycle

*Policy:* A machine-extracted criterion cannot enter production analysis before it is validated and promoted.

*Implementation:* `StructuredCriterion.lifecycleStatus` progression and promotion checklist in Phase 1C governance (see phase-1a audit).

### Visual severity distinction

*Policy:* Severity must have a visual distinction that does not rely on color alone.

*Implementation (UI):* high = red, medium = amber, low = blue, each paired with a non-color indicator (icon or label). This UI mapping is presentation-only; clinical severity values come from the backend policy snapshot execution.

---

## Governed snapshot model

Two governed artifacts control clinical output:

| Artifact | Pointer | Contents |
|----------|---------|----------|
| **Knowledge snapshot** | `active_snapshot_id` | `StructuredCriterion` records extracted from DailyMed / guidelines |
| **Clinical-policy snapshot** | `active_policy_snapshot_id` | Severity mapping, source hierarchy, conflict policy, ranking policy version |

**Invariant 8 (governed mode):** With `OPENRX_REQUIRE_GOVERNED_KNOWLEDGE=1`, if either snapshot is inactive, OpenRx may normalize and display patient data but must produce **zero** clinical findings, severities, recommendations, priorities, and clinical metrics.

---

## Analysis versioning

Every `ClinicalFinding[]` is scoped to one `AnalysisVersion` that pins:

- `knowledgeSnapshotId` / `knowledgeSnapshotHash`
- `severityPolicyVersion` (from active clinical-policy snapshot)
- `rankingPolicyVersion`
- `engineCommitHash`, `engineBuildId`

---

## What is generic infrastructure (not clinical knowledge)

These may remain in application code:

- Expression-tree evaluation (`expression_evaluator.py`)
- Coded patient-fact matching
- Evidence retrieval and provenance validation
- Policy snapshot **loaders** (not policy **content**)
- Knowledge snapshot activation / deactivation
- Deduplication, ranking **execution** (rank weights live in policy snapshot)
- Analysis versioning, persistence, authorization
- UI rendering of backend clinical objects

---

## Related documents

- [architecture.md](./architecture.md) — live pipeline and module map
- [phase-1a-clinical-audit.md](./phase-1a-clinical-audit.md) — finding inventory
- [phase-1-hardcoded-clinical-removal-audit.md](./phase-1-hardcoded-clinical-removal-audit.md) — file-level removal tracker
