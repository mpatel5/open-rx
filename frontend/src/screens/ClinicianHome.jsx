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
  draftIntakes = [],
  clinicianName = null,
  onNavigate,
  onOpenSubmission,
  onStartNewReview,
  onResumeDraft,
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
            <p className="muted">
              Open a patient-submitted report, or start a structured clinician review.
            </p>
          </div>
          <div className="cmc-dashboard-header-side">
            {clinicianName && <p className="cmc-dashboard-clinician">{clinicianName}</p>}
            {onStartNewReview && (
              <button type="button" className="primary-button" onClick={onStartNewReview}>
                Start structured review
              </button>
            )}
          </div>
        </header>

        <section className="cmc-dashboard-metrics" aria-label="Workflow buckets">
          <DashboardMetricCard
            label="Inbox requests"
            description="Patient reports assigned to you"
            value={workflowCounts[WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW] ?? 0}
          />
          <DashboardMetricCard
            label="Draft intakes"
            description="Structured reviews in progress"
            value={draftIntakes.length}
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

        {onResumeDraft && (
          <section className="cmc-panel-section" aria-labelledby="cmc-draft-intakes-title">
            <h2 id="cmc-draft-intakes-title" className="cmc-section-title">Draft intakes</h2>
            {draftIntakes.length === 0 ? (
              <div className="cmc-panel-empty"><p>No structured reviews in progress.</p></div>
            ) : (
              <div className="cmc-panel-list" role="list">
                {draftIntakes.map((draft) => (
                  <button
                    key={draft.id}
                    type="button"
                    className="cmc-panel-row cmc-panel-row--draft"
                    onClick={() => onResumeDraft(draft)}
                  >
                    <div className="cmc-panel-row-main">
                      <p className="cmc-panel-row-title">{draft.label}</p>
                      <p className="cmc-panel-row-meta">Step: {draft.intakeStepLabel}</p>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
