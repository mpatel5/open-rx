import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { WORKFLOW_BUCKET } from "../lib/clinicianRegistry";
import "../styles/clinical-mission-control.css";

function DashboardMetricCard({ label, description, value }) {
  return (
    <div className="cmc-dashboard-metric cmc-dashboard-metric--active">
      <p className="cmc-metric-label">{label}</p>
      <p className="cmc-metric-description">{description}</p>
      <p className="cmc-metric-value">{value}</p>
    </div>
  );
}

function PatientRow({ row, onOpenSubmission }) {
  const queueStatus = row.submission?.status === "accepted"
    ? { emoji: "🔵", label: "In review", tier: "medium" }
    : { emoji: "🟡", label: "Awaiting review", tier: "medium" };
  return (
    <article className="cmc-lifecycle-row">
      <div>
        <p className="cmc-attention-patient">{row.display.name}</p>
        <p className="cmc-panel-row-meta">{row.display.patientStatusLabel}</p>
        <p className="cmc-panel-row-diagnoses">{row.display.lastReviewedAt || row.display.diagnoses}</p>
      </div>
      <div className="cmc-lifecycle-row-actions">
        <span className={`cmc-priority-chip cmc-priority-chip--${queueStatus.tier}`}>
          {queueStatus.emoji} {queueStatus.label}
        </span>
        {row.submission && (
          <button type="button" className="secondary-button" onClick={() => onOpenSubmission?.(row.submission)}>
            Open review
          </button>
        )}
      </div>
    </article>
  );
}

export default function ClinicianHome({
  patientRows = [],
  workflowCounts = {},
  clinicianName = null,
  onNavigate,
  onOpenSubmission,
}) {
  const filteredRows = patientRows.filter(
    (row) => (row.workflowBucket || row.patient?.workflowBucket)
      === WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW
  );

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="dashboard"
        title="Clinical Mission Control"
        onNavigate={onNavigate}
        showCurrentReview={false}
      />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header cmc-dashboard-header">
          <div>
            <p className="cmc-nav-kicker">OpenRx Clinical Mission Control</p>
            <h1 className="cmc-patient-name">Patient review requests</h1>
            <p className="muted">Open a patient-submitted report, respond, and complete the handoff.</p>
          </div>
          <div className="cmc-dashboard-header-side">
            {clinicianName && <p className="cmc-dashboard-clinician">{clinicianName}</p>}
          </div>
        </header>

        <section className="cmc-dashboard-metrics" aria-label="Workflow buckets">
          <DashboardMetricCard
            label="Inbox requests"
            description="Patient reports assigned to you"
            value={workflowCounts[WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW] ?? 0}
          />
        </section>

        <section className="cmc-panel-section" aria-labelledby="cmc-lifecycle-title">
          <h2 id="cmc-lifecycle-title" className="cmc-section-title">
            Inbox requests
          </h2>
          {filteredRows.length === 0 ? (
            <div className="cmc-panel-empty">
              <p>No patient review requests are waiting.</p>
            </div>
          ) : (
            <div className="cmc-lifecycle-list">
              {filteredRows.map((row) => (
                <PatientRow
                  key={row.id || row.patientId}
                  row={row}
                  onOpenSubmission={onOpenSubmission}
                />
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
