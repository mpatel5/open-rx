import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import {
  PATIENT_STATUS_LABELS,
  REVIEW_STATUS_LABELS,
  WORKFLOW_BUCKET,
  WORKFLOW_BUCKET_LABELS,
} from "../lib/clinicianRegistry";
import "../styles/clinical-mission-control.css";

function PatientListRow({ row, onOpenPatient, onOpenReview }) {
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

export default function ClinicianPatients({
  patientRows = [],
  draftIntakes = [],
  onNavigate,
  onOpenPatient,
  onOpenCompletedReview,
  onResumeDraft,
  onStartNewReview,
}) {
  const grouped = Object.fromEntries(
    Object.values(WORKFLOW_BUCKET).map((bucket) => [bucket, []])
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
            <p className="muted">Long-lived patient records with immutable, versioned medication reviews.</p>
          </div>
          <button type="button" className="primary-button" onClick={onStartNewReview}>
            Start a new patient review
          </button>
        </header>

        {Object.entries(grouped).map(([bucket, rows]) => (
          rows.length > 0 && (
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
                  />
                ))}
              </div>
            </section>
          )
        ))}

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
      </main>
    </div>
  );
}
