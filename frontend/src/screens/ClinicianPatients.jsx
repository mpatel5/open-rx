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
  WORKFLOW_BUCKET.ACTIVE_PATIENTS,
  WORKFLOW_BUCKET.ARCHIVED_PATIENTS,
  WORKFLOW_BUCKET.DEMO_PATIENTS,
];

export default function ClinicianPatients({
  patientRows = [],
  onNavigate,
  onOpenPatient,
  onOpenCompletedReview,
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
              Patient-submitted medication reviews. New requests arrive in Inbox.
            </p>
          </div>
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

      </main>
    </div>
  );
}
