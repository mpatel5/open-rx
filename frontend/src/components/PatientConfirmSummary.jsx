import { allergyDisplayLabel, reproductiveLabel } from "../lib/adaptiveIntake";
import { pregnancyIntakeApplicable } from "../lib/pregnancyIntake";

function formatLabValue(key, value) {
  if (value == null || value === "") return null;
  const units = {
    creatinine: "mg/dL",
    egfr: "mL/min/1.73 m²",
    weight_kg: "kg",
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
    weight_kg: "Weight",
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

/** Per-med allergy deep-dive answers collected during high-risk follow-ups. */
function allergyDetailBlocksFromFollowUps(medFollowUps) {
  const blocks = [];
  for (const [medication, answers] of Object.entries(medFollowUps || {})) {
    const reactions = Array.isArray(answers?.allergy_reaction)
      ? answers.allergy_reaction
      : [];
    if (!reactions.length && !answers?.allergy_timing && !answers?.allergy_when) {
      continue;
    }
    blocks.push({
      medication,
      reactions,
      otherDescription: answers?.allergy_reaction_other || null,
      timing: answers?.allergy_timing || null,
      emergency: Array.isArray(answers?.allergy_emergency) ? answers.allergy_emergency : [],
      when: answers?.allergy_when || null,
      rechallenge: answers?.allergy_rechallenge || null,
    });
  }
  return blocks;
}

function EditableSection({ title, section, onEditSection, disabled, children }) {
  return (
    <button
      type="button"
      className="confirm-summary-section confirm-summary-section--editable"
      disabled={disabled}
      onClick={() => onEditSection?.(section)}
      aria-label={`Edit ${title}`}
    >
      <div className="confirm-summary-section-top">
        <h3 className="confirm-summary-heading">{title}</h3>
        <span className="confirm-summary-edit">Edit</span>
      </div>
      <div className="confirm-summary-section-body">{children}</div>
    </button>
  );
}

function PatientConfirmSummary({ profile, onEditSection, onConfirm, confirming, disabled }) {
  const meds = profile?.medications || [];
  const allergies = profile?.allergies || [];
  const nkda = Boolean(profile?.allergies_reviewed) && allergies.length === 0;
  const labs = Object.entries(profile?.labs || {})
    .filter(([key, value]) => key !== "crcl" && value != null && value !== "")
    .map(([key, value]) => formatLabValue(key, value))
    .filter(Boolean);
  const weightKg = profile?.weight_kg ?? profile?.vitals?.weight_kg;
  if (weightKg != null && weightKg !== "") {
    const weightLine = formatLabValue("weight_kg", weightKg);
    if (weightLine) labs.push(weightLine);
  }
  const pregnancy = reproductiveLabel(profile);
  const followUps = profile?.medFollowUps || {};
  const allergyDetailBlocks = allergyDetailBlocksFromFollowUps(followUps);
  const legacyAllergyDetails = profile?.allergyDetails || {};
  const hasAllergyReview = nkda || allergies.length > 0 || profile?.allergies_reviewed;

  return (
    <div className="confirm-summary">
      <p className="confirm-summary-hint">Tap a section below to change it.</p>

      <EditableSection
        title="Medications"
        section="medications"
        onEditSection={onEditSection}
        disabled={disabled || confirming}
      >
        {meds.length > 0 ? (
          <ul className="confirm-summary-list">
            {meds.map((med) => (
              <li key={med}>✓ {med}</li>
            ))}
          </ul>
        ) : (
          <p className="confirm-summary-empty">No medications yet</p>
        )}
      </EditableSection>

      <EditableSection
        title="Age"
        section="age"
        onEditSection={onEditSection}
        disabled={disabled || confirming}
      >
        <p>{profile?.age != null ? profile.age : "Not set"}</p>
      </EditableSection>

      <EditableSection
        title="Sex"
        section="sex"
        onEditSection={onEditSection}
        disabled={disabled || confirming}
      >
        <p>
          {profile?.sex === "female"
            ? "Female"
            : profile?.sex === "male"
              ? "Male"
              : "Not set"}
        </p>
      </EditableSection>

      {profile?.sex === "female" && pregnancyIntakeApplicable(profile) && (
        <EditableSection
          title="Pregnancy Status"
          section="pregnancy"
          onEditSection={onEditSection}
          disabled={disabled || confirming}
        >
          <p>{pregnancy || "Not set"}</p>
        </EditableSection>
      )}

      <EditableSection
        title="Medication Allergies"
        section="allergies"
        onEditSection={onEditSection}
        disabled={disabled || confirming}
      >
        {!hasAllergyReview ? (
          <p className="confirm-summary-empty">Not reviewed yet</p>
        ) : nkda ? (
          <p>No known medication allergies</p>
        ) : (
          <ul className="confirm-summary-list">
            {allergies.map((item) => (
              <li key={allergyDisplayLabel(item)}>✓ {allergyDisplayLabel(item)}</li>
            ))}
          </ul>
        )}
        {allergyDetailBlocks.length > 0 ? (
          allergyDetailBlocks.map((block) => (
            <div key={block.medication} className="confirm-summary-allergy-detail">
              <p>
                <strong>{block.medication}</strong>
              </p>
              {block.reactions.length > 0 && (
                <p>
                  Reaction: {block.reactions.join(", ")}
                  {block.otherDescription ? ` (${block.otherDescription})` : ""}
                </p>
              )}
              {block.timing && <p>Onset: {block.timing}</p>}
              {block.emergency.length > 0 && (
                <p>Emergency care: {block.emergency.join(", ")}</p>
              )}
              {block.when && <p>When: {block.when}</p>}
              {block.rechallenge && <p>Taken since: {block.rechallenge}</p>}
            </div>
          ))
        ) : (
          <>
            {legacyAllergyDetails?.reactions?.length > 0 && (
              <p>
                Reaction: {legacyAllergyDetails.reactions.join(", ")}
                {legacyAllergyDetails.otherDescription
                  ? ` (${legacyAllergyDetails.otherDescription})`
                  : ""}
              </p>
            )}
            {legacyAllergyDetails?.timing && <p>Onset: {legacyAllergyDetails.timing}</p>}
            {legacyAllergyDetails?.emergency?.length > 0 && (
              <p>Emergency care: {legacyAllergyDetails.emergency.join(", ")}</p>
            )}
            {legacyAllergyDetails?.when && <p>When: {legacyAllergyDetails.when}</p>}
            {legacyAllergyDetails?.rechallenge && (
              <p>Taken since: {legacyAllergyDetails.rechallenge}</p>
            )}
          </>
        )}
      </EditableSection>

      <EditableSection
        title="Lab Results"
        section="labs"
        onEditSection={onEditSection}
        disabled={disabled || confirming}
      >
        {labs.length > 0 ? (
          <ul className="confirm-summary-list">
            {labs.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p className="confirm-summary-empty">None entered — tap to add</p>
        )}
      </EditableSection>

      {Object.keys(followUps).length > 0 && (
        <EditableSection
          title="Medication Details"
          section="med_details"
          onEditSection={onEditSection}
          disabled={disabled || confirming}
        >
          <ul className="confirm-summary-list">
            {Object.entries(followUps).map(([med, answers]) => (
              <li key={med}>
                <strong>{med}</strong>
                {answers.indication ? ` — ${answers.indication}` : ""}
                {answers.duration ? ` (${answers.duration})` : ""}
                {answers.start_date ? ` · started ${answers.start_date}` : ""}
              </li>
            ))}
          </ul>
        </EditableSection>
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
      </div>
    </div>
  );
}

export default PatientConfirmSummary;
