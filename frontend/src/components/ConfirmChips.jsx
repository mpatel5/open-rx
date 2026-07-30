function chipEntries(extracted) {
  if (!extracted) return [];
  const chips = [];
  if (extracted.name) chips.push({ key: "name", label: "Patient", value: extracted.name });
  if (extracted.age != null) chips.push({ key: "age", label: "Age", value: String(extracted.age) });
  if (extracted.sex) {
    const sexLabel =
      extracted.sex === "female"
        ? "Female"
        : extracted.sex === "male"
          ? "Male"
          : extracted.sex === "intersex"
            ? "Intersex"
            : extracted.sex;
    chips.push({ key: "sex", label: "Sex", value: sexLabel });
  }
  for (const med of extracted.medications || []) {
    chips.push({ key: `med:${med}`, label: "Med", value: med, kind: "med" });
  }
  for (const condition of extracted.conditions || []) {
    chips.push({ key: `dx:${condition}`, label: "Dx", value: condition, kind: "dx" });
  }
  for (const allergy of extracted.allergies || []) {
    const label = typeof allergy === "string"
      ? allergy
      : (allergy?.allergy || allergy?.reported_allergen || allergy?.normalized_name || "");
    if (!label) continue;
    chips.push({ key: `allergy:${label}`, label: "Allergy", value: label, kind: "allergy" });
  }
  for (const [lab, value] of Object.entries(extracted.labs || {})) {
    chips.push({ key: `lab:${lab}`, label: lab.toUpperCase(), value: String(value), kind: "lab" });
  }
  if (extracted.pregnant === true) chips.push({ key: "pregnant", label: "Pregnant", value: "Yes" });
  if (extracted.pregnant === false) chips.push({ key: "pregnant", label: "Pregnant", value: "No" });
  if (extracted.pregnant === null && "pregnant" in (extracted || {})) {
    chips.push({ key: "pregnant", label: "Pregnant", value: "Not sure" });
  }
  if (extracted.breastfeeding === true) {
    chips.push({ key: "bf", label: "Breastfeeding", value: "Yes" });
  }
  if (extracted.breastfeeding === false) {
    chips.push({ key: "bf", label: "Breastfeeding", value: "No" });
  }
  if (extracted.menopausal === true) {
    chips.push({ key: "meno", label: "Menopause", value: "Yes" });
  }
  if (extracted.menopausal === false) {
    chips.push({ key: "meno", label: "Menopause", value: "No" });
  }
  if (extracted.menopausal === null && "menopausal" in (extracted || {})) {
    chips.push({ key: "meno", label: "Menopause", value: "Not sure" });
  }
  return chips;
}

function ConfirmChips({ extracted, onConfirm, onEdit, confirming, disabled }) {
  const chips = chipEntries(extracted);
  const medCount = (extracted?.medications || []).length;

  return (
    <div className="confirm-block">
      <p className="confirm-lead">
        Confirm before running the clinical engine
        {extracted?.summary ? ` — ${extracted.summary}` : "."}
      </p>
      {chips.length === 0 ? (
        <p className="muted">No structured fields extracted yet. Add medications and try again.</p>
      ) : (
        <div className="confirm-chips">
          {chips.map((chip) => (
            <span key={chip.key} className={`confirm-chip confirm-chip--${chip.kind || "meta"}`}>
              <span className="confirm-chip-label">{chip.label}</span>
              {chip.value}
            </span>
          ))}
        </div>
      )}
      <div className="note-buttons">
        <button
          className="primary-button"
          onClick={onConfirm}
          disabled={disabled || confirming || medCount === 0}
        >
          {confirming ? "Running engine…" : "Looks right — run analysis"}
        </button>
        <button className="secondary-button" onClick={onEdit} disabled={confirming}>
          Edit case text
        </button>
      </div>
      {medCount === 0 && (
        <p className="muted">At least one medication is required to run the engine.</p>
      )}
    </div>
  );
}

export default ConfirmChips;
