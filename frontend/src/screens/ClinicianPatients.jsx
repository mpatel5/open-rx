import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { sortAttentionRows } from "../lib/clinicalCommandCenter";
import {
  formatPanelTimestamp,
  sortCompletedReviewRows,
  urgencyBadgeText,
} from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

function PatientListRow({ row, onOpen }) {
  const { display, summary } = row;
  const demographics = [
    display.age != null ? `${display.age}y` : null,
    display.sex || null,
  ].filter(Boolean).join(" · ");

  return (
    <button type="button" className="cmc-panel-row" onClick={() => onOpen(row)}>
      <div className="cmc-panel-row-main">
        <p className="cmc-panel-row-title">{display.name}</p>
        {demographics && <p className="cmc-panel-row-meta">{demographics}</p>}
        <p className="cmc-panel-row-diagnoses">{display.diagnoses}</p>
      </div>
      <div className="cmc-panel-row-side">
        <span className={`cmc-priority-chip cmc-priority-chip--${row.priorityTier || "low"}`}>
          {row.priorityEmoji} {row.priorityLabel || "Low"}
        </span>
        <p className="cmc-panel-row-status">{display.statusLabel}</p>
        <p className="cmc-panel-row-time">
          {urgencyBadgeText(summary)}
        </p>
        <p className="cmc-panel-row-time">
          Last reviewed{" "}
          <time dateTime={summary.lastReviewedAt || undefined}>
            {formatPanelTimestamp(summary.lastReviewedAt)}
          </time>
        </p>
      </div>
    </button>
  );
}

function DraftIntakeRow({ draft, onResume }) {
  return (
    <button
      type="button"
      className="cmc-panel-row cmc-panel-row--draft"
      onClick={() => onResume(draft)}
    >
      <div className="cmc-panel-row-main">
        <p className="cmc-panel-row-title">{draft.label}</p>
        <p className="cmc-panel-row-meta">Step: {draft.intakeStepLabel}</p>
      </div>
      <div className="cmc-panel-row-side">
        <p className="cmc-panel-row-time">
          Updated{" "}
          <time dateTime={draft.updatedAt}>
            {formatPanelTimestamp(draft.updatedAt)}
          </time>
        </p>
      </div>
    </button>
  );
}

export default function ClinicianPatients({
  completedReviews = [],
  draftIntakes = [],
  onNavigate,
  onOpenCompletedReview,
  onResumeDraft,
  onStartNewReview,
}) {
  const attentionRows = sortAttentionRows(completedReviews);
  const alphabetical = sortCompletedReviewRows(completedReviews);

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="patients" title="Patients" onNavigate={onNavigate} />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Patients</h1>
            <p className="muted">All medication reviews on your panel.</p>
          </div>
          <button type="button" className="primary-button" onClick={onStartNewReview}>
            Start a new patient review
          </button>
        </header>

        <section className="cmc-panel-section" aria-labelledby="cmc-patients-urgent-title">
          <h2 id="cmc-patients-urgent-title" className="cmc-section-title">By urgency</h2>
          {attentionRows.length === 0 ? (
            <div className="cmc-panel-empty"><p>No completed reviews yet.</p></div>
          ) : (
            <div className="cmc-panel-list" role="list">
              {attentionRows.map((row) => (
                <PatientListRow key={row.id} row={row} onOpen={onOpenCompletedReview} />
              ))}
            </div>
          )}
        </section>

        <section className="cmc-panel-section" aria-labelledby="cmc-patients-alpha-title">
          <h2 id="cmc-patients-alpha-title" className="cmc-section-title">Alphabetical</h2>
          <div className="cmc-panel-list" role="list">
            {alphabetical.map((row) => (
              <PatientListRow key={`alpha-${row.id}`} row={row} onOpen={onOpenCompletedReview} />
            ))}
          </div>
        </section>

        <section className="cmc-panel-section" aria-labelledby="cmc-in-progress-title">
          <h2 id="cmc-in-progress-title" className="cmc-section-title">In progress</h2>
          {draftIntakes.length === 0 ? (
            <div className="cmc-panel-empty"><p>No reviews in progress.</p></div>
          ) : (
            <div className="cmc-panel-list" role="list">
              {draftIntakes.map((draft) => (
                <DraftIntakeRow key={draft.id} draft={draft} onResume={onResumeDraft} />
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
