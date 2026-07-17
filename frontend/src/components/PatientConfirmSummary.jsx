import { reproductiveLabel } from "../lib/adaptiveIntake";

function formatLabValue(key, value) {
  if (value == null || value === "") return null;
  const units = {
    creatinine: "mg/dL",
    egfr: "mL/min/1.73 m²",
    potassium: "mEq/L",
    hba1c: "%",
    ast: "U/L",
    alt: "U/L",
    ldl: "mg/dL",
    hdl: "mg/dL",
    triglycerides: "mg/dL",
    inr: "",
  };
  const labels = {
    creatinine: "Creatinine",
    egfr: "eGFR",
    potassium: "Potassium",
    hba1c: "Hemoglobin A1c",
    ast: "AST",
    alt: "ALT",
    ldl: "LDL",
    hdl: "HDL",
    triglycerides: "Triglycerides",
    inr: "INR",
  };
  const unit = units[key] || "";
  return `${labels[key] || key} — ${value}${unit ? ` ${unit}` : ""}`;
}

function PatientConfirmSummary({ profile, onEdit, onConfirm, confirming, disabled }) {
  const meds = profile?.medications || [];
  const allergies = profile?.allergies || [];
  const nkda = Boolean(profile?.allergies_reviewed) && allergies.length === 0;
  const labs = Object.entries(profile?.labs || {})
    .map(([key, value]) => formatLabValue(key, value))
    .filter(Boolean);
  const pregnancy = reproductiveLabel(profile);
  const followUps = profile?.medFollowUps || {};

  return (
    <div className="confirm-summary">
      {meds.length > 0 && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Medications</h3>
          <ul className="confirm-summary-list">
            {meds.map((med) => (
              <li key={med}>✓ {med}</li>
            ))}
          </ul>
        </section>
      )}

      {profile?.age != null && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Age</h3>
          <p>{profile.age}</p>
        </section>
      )}

      {profile?.sex && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Sex</h3>
          <p>{profile.sex === "female" ? "Female" : profile.sex === "male" ? "Male" : profile.sex}</p>
        </section>
      )}

      {pregnancy && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Pregnancy Status</h3>
          <p>{pregnancy}</p>
        </section>
      )}

      {(nkda || allergies.length > 0) && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Medication Allergies</h3>
          {nkda ? (
            <p>No known medication allergies</p>
          ) : (
            <ul className="confirm-summary-list">
              {allergies.map((item) => (
                <li key={item}>✓ {item}</li>
              ))}
            </ul>
          )}
          {profile?.allergyDetails?.reactions?.length > 0 && (
            <p>
              Reaction: {profile.allergyDetails.reactions.join(", ")}
              {profile.allergyDetails.otherDescription
                ? ` (${profile.allergyDetails.otherDescription})`
                : ""}
            </p>
          )}
          {profile?.allergyDetails?.timing && <p>Onset: {profile.allergyDetails.timing}</p>}
          {profile?.allergyDetails?.emergency?.length > 0 && (
            <p>Emergency care: {profile.allergyDetails.emergency.join(", ")}</p>
          )}
          {profile?.allergyDetails?.when && <p>When: {profile.allergyDetails.when}</p>}
          {profile?.allergyDetails?.rechallenge && (
            <p>Taken since: {profile.allergyDetails.rechallenge}</p>
          )}
        </section>
      )}

      {labs.length > 0 && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Lab Results</h3>
          <ul className="confirm-summary-list">
            {labs.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      )}

      {Object.keys(followUps).length > 0 && (
        <section className="confirm-summary-section">
          <h3 className="confirm-summary-heading">Medication Details</h3>
          <ul className="confirm-summary-list">
            {Object.entries(followUps).map(([med, answers]) => (
              <li key={med}>
                <strong>{med}</strong>
                {answers.indication ? ` — ${answers.indication}` : ""}
                {answers.duration ? ` (${answers.duration})` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="note-buttons">
        <button
          type="button"
          className="primary-button"
          onClick={onConfirm}
          disabled={disabled || confirming || meds.length === 0}
        >
          {confirming ? "Reviewing…" : "Looks Good"}
        </button>
        <button type="button" className="secondary-button" onClick={onEdit} disabled={confirming}>
          Edit Information
        </button>
      </div>
    </div>
  );
}

export default PatientConfirmSummary;
