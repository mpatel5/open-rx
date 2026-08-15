import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import {
  PATIENT_STATUS,
  WORKFLOW_BUCKET,
  WORKFLOW_BUCKET_LABELS,
} from "../lib/clinicianRegistry";
import "../styles/clinical-mission-control.css";

function PatientListRow({ row, onOpenPatient, onOpenReview, onDeletePatient, showDelete = false }) {
  const latestReview = row.latestReview || row.patient?.latestReview;
  return (
    <button type="button" className="cmc-panel-row" onClick={() => onOpenPatient?.(row)}>
      <div className="cmc-panel-row-main">
        <p className="cmc-panel-row-title">{row.display.name}</p>
        <p className="cmc-panel-row-meta">
          Patient: {row.display.patientStatusLabel}
          {latestReview ? ` · Review: ${row.display.latestReviewStatusLabel}` : ""}
          {row.display.environment ? ` · ${row.display.environment}` : ""}
        </p>
        <p className="cmc-panel-row-diagnoses">{row.display.lastReviewedAt || row.display.diagnoses}</p>
      </div>
      <div className="cmc-panel-row-side">
        {showDelete && row.patientId && (
          <button
            type="button"
            className="secondary-button cmc-save-case-delete"
            onClick={(event) => {
              event.stopPropagation();
              onDeletePatient?.(row.patientId);
            }}
          >
            Delete
          </button>
        )}
        {row.caseEntry && (
          <button
            type="button"
            className="secondary-button"
            onClick={(event) => {
              event.stopPropagation();
              onOpenReview?.(row);
            }}
          >
            Open review
          </button>
        )}
      </div>
    </button>
  );
}

const PATIENT_BUCKET_ORDER = [
  WORKFLOW_BUCKET.RECENTLY_COMPLETED,
  WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW,
  WORKFLOW_BUCKET.IN_PROGRESS_REVIEWS,
  WORKFLOW_BUCKET.ACTIVE_PATIENTS,
  WORKFLOW_BUCKET.ARCHIVED_PATIENTS,
];

export default function ClinicianPatients({
  patientRows = [],
  draftIntakes = [],
  onNavigate,
  onOpenPatient,
  onOpenCompletedReview,
  onResumeDraft,
  onStartNewReview,
  onDeletePatient,
}) {
  const grouped = Object.fromEntries(
    PATIENT_BUCKET_ORDER.map((bucket) => [bucket, []])
  );
  for (const row of patientRows) {
    const bucket = row.workflowBucket || row.patient?.workflowBucket || WORKFLOW_BUCKET.ACTIVE_PATIENTS;
    if (grouped[bucket]) grouped[bucket].push(row);
  }

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="patients" title="Patients" onNavigate={onNavigate} />

      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Patients</h1>
            <p className="muted">
              Patient records and structured medication reviews. New patient requests also arrive in Inbox.
            </p>
          </div>
          {onStartNewReview && (
            <button type="button" className="primary-button" onClick={onStartNewReview}>
              Start a new patient review
            </button>
          )}
        </header>

        {PATIENT_BUCKET_ORDER.map((bucket) => {
          const rows = grouped[bucket] || [];
          if (!rows.length) return null;
          return (
            <section key={bucket} className="cmc-panel-section" aria-labelledby={`patients-${bucket}`}>
              <h2 id={`patients-${bucket}`} className="cmc-section-title">
                {WORKFLOW_BUCKET_LABELS[bucket]} ({rows.length})
              </h2>
              <div className="cmc-panel-list" role="list">
                {rows.map((row) => (
                  <PatientListRow
                    key={row.patientId || row.id}
                    row={row}
                    onOpenPatient={onOpenPatient}
                    onOpenReview={onOpenCompletedReview}
                    onDeletePatient={onDeletePatient}
                    showDelete={
                      bucket === WORKFLOW_BUCKET.ARCHIVED_PATIENTS
                      && row.patient?.status === PATIENT_STATUS.ARCHIVED
                    }
                  />
                ))}
              </div>
            </section>
          );
        })}

        {onResumeDraft && (
          <section className="cmc-panel-section" aria-labelledby="cmc-in-progress-title">
            <h2 id="cmc-in-progress-title" className="cmc-section-title">Draft intakes</h2>
            {draftIntakes.length === 0 ? (
              <div className="cmc-panel-empty"><p>No reviews in progress.</p></div>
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
