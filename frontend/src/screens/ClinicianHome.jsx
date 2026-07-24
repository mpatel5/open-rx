import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import {
  formatPanelTimestamp,
  sortCompletedReviewRows,
  urgencyBadgeText,
} from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

function UrgencyBadge({ summary }) {
  const tone = !summary?.findingsAvailable || summary.urgentFindingsCount == null
    ? "unknown"
    : summary.urgentFindingsCount > 0
      ? "high"
      : summary.highestSeverity === "none"
        ? "none"
        : "low";

  return (
    <span className={`cmc-panel-urgency cmc-panel-urgency--${tone}`}>
      {urgencyBadgeText(summary)}
    </span>
  );
}

function CompletedPatientRow({ row, onOpen }) {
  const { display, summary } = row;
  const demographics = [
    display.age != null ? `${display.age}y` : null,
    display.sex || null,
  ].filter(Boolean).join(" · ");

  return (
    <button
      type="button"
      className="cmc-panel-row"
      onClick={() => onOpen(row)}
    >
      <div className="cmc-panel-row-main">
        <p className="cmc-panel-row-title">{display.name}</p>
        {demographics && <p className="cmc-panel-row-meta">{demographics}</p>}
        <p className="cmc-panel-row-diagnoses">{display.diagnoses}</p>
      </div>
      <div className="cmc-panel-row-side">
        <UrgencyBadge summary={summary} />
        <p className="cmc-panel-row-status">{display.statusLabel}</p>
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

export default function ClinicianHome({
  completedReviews = [],
  draftIntakes = [],
  onNavigate,
  onOpenCompletedReview,
  onResumeDraft,
  onStartNewReview,
}) {
  const sortedPatients = sortCompletedReviewRows(completedReviews);

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="patients"
        title="Clinician Home"
        onNavigate={onNavigate}
      />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Your panel</h1>
            <p className="muted">
              See which patient needs attention first, then open Mission Control for priorities.
            </p>
          </div>
          <button type="button" className="primary-button" onClick={onStartNewReview}>
            Start a new patient review
          </button>
        </header>

        <section className="cmc-panel-section" aria-labelledby="cmc-your-patients-title">
          <h2 id="cmc-your-patients-title" className="cmc-section-title">Your patients</h2>
          {sortedPatients.length === 0 ? (
            <div className="cmc-panel-empty">
              <p>No completed reviews yet.</p>
              <button type="button" className="secondary-button" onClick={onStartNewReview}>
                Start a new patient review
              </button>
            </div>
          ) : (
            <div className="cmc-panel-list" role="list">
              {sortedPatients.map((row) => (
                <CompletedPatientRow
                  key={row.id}
                  row={row}
                  onOpen={onOpenCompletedReview}
                />
              ))}
            </div>
          )}
        </section>

        <section className="cmc-panel-section" aria-labelledby="cmc-in-progress-title">
          <h2 id="cmc-in-progress-title" className="cmc-section-title">In progress</h2>
          {draftIntakes.length === 0 ? (
            <div className="cmc-panel-empty">
              <p>No reviews in progress.</p>
            </div>
          ) : (
            <div className="cmc-panel-list" role="list">
              {draftIntakes.map((draft) => (
                <DraftIntakeRow
                  key={draft.id}
                  draft={draft}
                  onResume={onResumeDraft}
                />
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
