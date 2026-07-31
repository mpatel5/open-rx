import { formatReviewDate } from "../../lib/clinicalMissionControl";

export default function PatientHeader({ patient }) {
  if (!patient) return null;

  return (
    <header className="cmc-patient-header">
      <div className="cmc-patient-header-main">
        <div>
          <h1 className="cmc-patient-name">{patient.name}</h1>
          <p className="cmc-patient-demographics">
            {patient.age != null ? `${patient.age}y` : "Age unknown"}
            {patient.sex ? ` · ${patient.sex}` : ""}
          </p>
        </div>
        <div className="cmc-patient-header-meta">
          <span className={`cmc-status-badge cmc-status-badge--${patient.status?.tone || "ok"}`}>
            {patient.status?.label || "Stable"}
          </span>
          <p className="cmc-next-review">
            Next review <strong>{formatReviewDate(patient.nextReviewDate)}</strong>
          </p>
        </div>
      </div>

      {patient.diagnoses?.length > 0 && (
        <ul className="cmc-diagnosis-tags" aria-label="Active diagnoses">
          {patient.diagnoses.map((diagnosis) => (
            <li key={diagnosis} className="cmc-diagnosis-tag">{diagnosis}</li>
          ))}
        </ul>
      )}
    </header>
  );
}
