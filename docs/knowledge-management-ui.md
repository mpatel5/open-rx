# Knowledge Management UI (Phase 3.3)

**Status:** Active  
**API prefix:** `/api/knowledge/*`  
**UI:** Clinician shell → **Knowledge** nav (`ClinicianGuidelines.jsx`)

Operationalizes the existing governed knowledge lifecycle without new architecture.

## Views

| View | API | Purpose |
|------|-----|---------|
| Dashboard | `GET /api/knowledge/dashboard` | Aggregated operational status |
| Snapshot history | `GET /api/knowledge/snapshots` | Immutable snapshot audit |
| Active snapshot | `GET /api/knowledge/snapshots/active` | Current activation pointer |
| Activation | `POST /api/knowledge/snapshots/activate` | Point `active.json` at a snapshot |
| Rollback | `POST /api/knowledge/snapshots/rollback` | Clear active snapshot |
| Candidate queue | `GET /api/knowledge/candidates` | Pending extraction packages |
| Candidate detail | `GET /api/knowledge/candidates/{guideline_id}/{candidate_id}` | Review artifact |
| Review | `POST /api/knowledge/candidates/{guideline_id}/{candidate_id}/review` | Mark reviewed/rejected |
| Promotion | `POST /api/knowledge/promote` | Promote reviewed candidates to snapshot |
| Registry | `GET /api/knowledge/registry` | Migration coverage per rule |
| Feature flags | `GET /api/knowledge/feature-flags` | Runtime authority flags |
| Promotion history | `GET /api/knowledge/promotions` | Lifecycle audit trail |
| Provenance | `GET /api/knowledge/provenance/{criterion_id}` | Source span → criterion trace |

All routes require clinician bearer authentication.

## Backend module

`backend/services/knowledge/management.py` — read/write orchestration over existing promotion and snapshot services.

## Related docs

- [governed-guideline-migration-coverage.md](./governed-guideline-migration-coverage.md)
- [openrx-completion-charter.md](./openrx-completion-charter.md)
