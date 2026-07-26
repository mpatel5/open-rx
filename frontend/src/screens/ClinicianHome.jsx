import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import {
  buildPanelDashboardMetrics,
  sortAttentionRows,
} from "../lib/clinicalCommandCenter";
import {
  formatPanelTimestamp,
} from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

function DashboardMetricCard({ label, value }) {
  return (
    <article className="cmc-dashboard-metric">
      <p className="cmc-metric-label">{label}</p>
      <p className="cmc-metric-value">{value}</p>
    </article>
  );
}

function AttentionTableRow({ row, onOpen }) {
  const demographics = [
    row.display.age != null ? `${row.display.age}y` : null,
    row.display.sex || null,
  ].filter(Boolean).join(" · ");

  return (
    <tr className="cmc-attention-row">
      <th scope="row">
        <button type="button" className="cmc-attention-patient" onClick={() => onOpen(row)}>
          {row.display.name}
        </button>
        {demographics && <span className="cmc-attention-meta">{demographics}</span>}
      </th>
      <td>
        <span className={`cmc-priority-chip cmc-priority-chip--${row.priorityTier}`}>
          <span aria-hidden="true">{row.priorityEmoji}</span>
          {row.priorityLabel}
        </span>
      </td>
      <td>{row.attentionReason}</td>
      <td>
        <button type="button" className="secondary-button cmc-attention-action" onClick={() => onOpen(row)}>
          Review
        </button>
      </td>
    </tr>
  );
}

export default function ClinicianHome({
  completedReviews = [],
  draftIntakes = [],
  clinicianName = null,
  onNavigate,
  onOpenCompletedReview,
  onStartNewReview,
}) {
  const metrics = buildPanelDashboardMetrics(completedReviews, draftIntakes);
  const attentionRows = sortAttentionRows(completedReviews);

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="dashboard"
        title="Clinical Mission Control"
        onNavigate={onNavigate}
      />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header cmc-dashboard-header">
          <div>
            <p className="cmc-nav-kicker">OpenRx Clinical Mission Control</p>
            <h1 className="cmc-patient-name">Who needs you right now?</h1>
            <p className="muted">
              Work sorted by clinical urgency — not alphabetically.
            </p>
          </div>
          <div className="cmc-dashboard-header-side">
            {clinicianName && <p className="cmc-dashboard-clinician">{clinicianName}</p>}
            <button type="button" className="primary-button" onClick={onStartNewReview}>
              Start a new patient review
            </button>
          </div>
        </header>

        <section className="cmc-dashboard-metrics" aria-label="Panel metrics">
          <DashboardMetricCard label="Patients today" value={metrics.patientsToday} />
          <DashboardMetricCard label="Immediate risks" value={metrics.immediateRisks} />
          <DashboardMetricCard label="Medication reviews" value={metrics.medicationReviews} />
          <DashboardMetricCard label="Awaiting follow-up" value={metrics.awaitingFollowUp} />
          <DashboardMetricCard label="Critical alerts" value={metrics.criticalAlerts} />
        </section>

        <section className="cmc-panel-section" aria-labelledby="cmc-attention-title">
          <div className="cmc-section-heading">
            <h2 id="cmc-attention-title" className="cmc-section-title">Patients requiring attention</h2>
            <p className="muted">Sorted by urgency — open Mission Control to act.</p>
          </div>
          {attentionRows.length === 0 ? (
            <div className="cmc-panel-empty">
              <p>No completed reviews yet.</p>
              <button type="button" className="secondary-button" onClick={onStartNewReview}>
                Start a new patient review
              </button>
            </div>
          ) : (
            <div className="cmc-attention-table-wrap">
              <table className="cmc-attention-table">
                <thead>
                  <tr>
                    <th scope="col">Patient</th>
                    <th scope="col">Priority</th>
                    <th scope="col">Reason</th>
                    <th scope="col">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {attentionRows.map((row) => (
                    <AttentionTableRow
                      key={row.id}
                      row={row}
                      onOpen={onOpenCompletedReview}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
