import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { sortAttentionRows } from "../lib/clinicalCommandCenter";
import { WORKFLOW_BUCKET, WORKFLOW_BUCKET_LABELS } from "../lib/clinicianRegistry";
import "../styles/clinical-mission-control.css";

function DashboardMetricCard({ label, value, active, onClick }) {
  return (
    <button
      type="button"
      className={`cmc-dashboard-metric cmc-dashboard-metric--button${active ? " cmc-dashboard-metric--active" : ""}`}
      onClick={onClick}
    >
      <p className="cmc-metric-label">{label}</p>
      <p className="cmc-metric-value">{value}</p>
    </button>
  );
}

function PatientRow({ row, onOpenPatient, onOpenReview }) {
  const latestReview = row.latestReview || row.patient?.latestReview;
  return (
    <article className="cmc-lifecycle-row">
      <div>
        <button type="button" className="cmc-attention-patient" onClick={() => onOpenPatient?.(row)}>
          {row.display.name}
        </button>
        <p className="cmc-panel-row-meta">
          {row.display.patientStatusLabel}
          {latestReview ? ` · Latest review: ${row.display.latestReviewStatusLabel}` : ""}
        </p>
        <p className="cmc-panel-row-diagnoses">{row.display.lastReviewedAt || row.display.diagnoses}</p>
      </div>
      <div className="cmc-lifecycle-row-actions">
        <span className={`cmc-priority-chip cmc-priority-chip--${row.priorityTier || "low"}`}>
          {row.priorityEmoji} {row.priorityLabel || "Low"}
        </span>
        {row.caseEntry && (
          <button type="button" className="secondary-button" onClick={() => onOpenReview?.(row)}>
            Review
          </button>
        )}
      </div>
    </article>
  );
}

const DASHBOARD_BUCKETS = [
  WORKFLOW_BUCKET.ACTIVE_PATIENTS,
  WORKFLOW_BUCKET.IN_PROGRESS_REVIEWS,
  WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW,
  WORKFLOW_BUCKET.RECENTLY_COMPLETED,
  WORKFLOW_BUCKET.ARCHIVED_PATIENTS,
  WORKFLOW_BUCKET.DEMO_PATIENTS,
];

export default function ClinicianHome({
  patientRows = [],
  workflowCounts = {},
  bucketFilter = WORKFLOW_BUCKET.ACTIVE_PATIENTS,
  clinicianName = null,
  onNavigate,
  onBucketFilterChange,
  onOpenPatient,
  onOpenCompletedReview,
  onStartNewReview,
}) {
  const filteredRows = patientRows.filter(
    (row) => (row.workflowBucket || row.patient?.workflowBucket) === bucketFilter
  );
  const activeAttention = sortAttentionRows(
    patientRows.filter((row) => (
      (row.workflowBucket || row.patient?.workflowBucket) === WORKFLOW_BUCKET.ACTIVE_PATIENTS
      && row.caseEntry
    ))
  );

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="dashboard" title="Clinical Mission Control" onNavigate={onNavigate} />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header cmc-dashboard-header">
          <div>
            <p className="cmc-nav-kicker">OpenRx Clinical Mission Control</p>
            <h1 className="cmc-patient-name">Who needs you right now?</h1>
            <p className="muted">Patient status and review status are tracked separately — reviews are immutable snapshots.</p>
          </div>
          <div className="cmc-dashboard-header-side">
            {clinicianName && <p className="cmc-dashboard-clinician">{clinicianName}</p>}
            <button type="button" className="primary-button" onClick={onStartNewReview}>
              Start a new patient review
            </button>
          </div>
        </header>

        <section className="cmc-dashboard-metrics" aria-label="Workflow buckets">
          {DASHBOARD_BUCKETS.map((bucket) => (
            <DashboardMetricCard
              key={bucket}
              label={WORKFLOW_BUCKET_LABELS[bucket]}
              value={workflowCounts[bucket] ?? 0}
              active={bucketFilter === bucket}
              onClick={() => onBucketFilterChange?.(bucket)}
            />
          ))}
        </section>

        {bucketFilter === WORKFLOW_BUCKET.ACTIVE_PATIENTS && activeAttention.length > 0 && (
          <section className="cmc-panel-section" aria-labelledby="cmc-attention-title">
            <h2 id="cmc-attention-title" className="cmc-section-title">Active patients — requiring attention</h2>
            <div className="cmc-lifecycle-list">
              {activeAttention.map((row) => (
                <PatientRow
                  key={row.patientId || row.id}
                  row={row}
                  onOpenPatient={onOpenPatient}
                  onOpenReview={onOpenCompletedReview}
                />
              ))}
            </div>
          </section>
        )}

        <section className="cmc-panel-section" aria-labelledby="cmc-lifecycle-title">
          <h2 id="cmc-lifecycle-title" className="cmc-section-title">
            {WORKFLOW_BUCKET_LABELS[bucketFilter] || "Patients"}
          </h2>
          {filteredRows.length === 0 ? (
            <div className="cmc-panel-empty">
              <p>No patients in this workflow bucket.</p>
            </div>
          ) : (
            <div className="cmc-lifecycle-list">
              {filteredRows.map((row) => (
                <PatientRow
                  key={row.patientId || row.id}
                  row={row}
                  onOpenPatient={onOpenPatient}
                  onOpenReview={onOpenCompletedReview}
                />
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
