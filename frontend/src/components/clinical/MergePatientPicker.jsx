import { PATIENT_ENVIRONMENT, PATIENT_STATUS_LABELS } from "../../lib/clinicianRegistry";
import { formatPanelTimestamp } from "../../lib/clinicianPatientPanel";

function candidateMedications(patient) {
  const meds = patient?.latestReview?.intakeProfile?.medications
    || patient?.demographics?.medications
    || [];
  if (!meds.length) return "—";
  const names = meds.map((item) => (typeof item === "string" ? item : item?.name)).filter(Boolean);
  return names.slice(0, 3).join(", ") || "—";
}

export default function MergePatientPicker({
  sourcePatient,
  candidates = [],
  onCancel,
  onConfirm,
}) {
  return (
    <div className="cmc-dialog-backdrop" role="presentation">
      <div className="cmc-dialog cmc-dialog--wide" role="dialog" aria-labelledby="merge-patient-title">
        <h2 id="merge-patient-title">Merge patients</h2>
        <p className="muted">
          Record being merged: <strong>{sourcePatient?.displayName}</strong>
        </p>
        <p className="muted">Select the surviving patient record. The source will be marked merged — never deleted.</p>

        {candidates.length === 0 ? (
          <p className="muted">No other patients available to merge into.</p>
        ) : (
          <div className="cmc-merge-candidate-list">
            {candidates.map((candidate) => (
              <button
                key={candidate.id}
                type="button"
                className="cmc-merge-candidate"
                onClick={() => onConfirm(candidate.id)}
              >
                <p className="cmc-panel-row-title">{candidate.displayName}</p>
                <p className="cmc-panel-row-meta">
                  DOB: {candidate.dateOfBirth || "—"} · MRN: {candidate.medicalRecordNumber || "—"}
                </p>
                <p className="cmc-panel-row-meta">
                  {candidate.contact?.email || candidate.contact?.phone || "No contact on file"}
                </p>
                <p className="cmc-panel-row-meta">
                  Last review: {candidate.latestReview?.completedAt
                    ? formatPanelTimestamp(candidate.latestReview.completedAt)
                    : "—"}
                </p>
                <p className="cmc-panel-row-diagnoses">Meds: {candidateMedications(candidate)}</p>
                <p className="cmc-panel-row-meta">
                  Patient: {PATIENT_STATUS_LABELS[candidate.status] || candidate.status}
                  · Environment: {candidate.environment === PATIENT_ENVIRONMENT.DEMO ? "Demo" : "Production"}
                </p>
              </button>
            ))}
          </div>
        )}

        <div className="cmc-dialog-actions">
          <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  );
}
