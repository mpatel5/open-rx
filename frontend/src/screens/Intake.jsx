import { useState } from "react";
import { analyzeManual } from "../api";

const LAB_FIELDS = [
  { key: "egfr", label: "eGFR", unit: "mL/min/1.73m²" },
  { key: "creatinine", label: "Creatinine", unit: "mg/dL" },
  { key: "potassium", label: "Potassium", unit: "mEq/L" },
  { key: "inr", label: "INR", unit: "" },
  { key: "sodium", label: "Sodium", unit: "mEq/L" },
];

const COPY = {
  clinician: {
    title: "Enter patient details",
    meds: "Medications (one per line, include strength if known)",
    medsPlaceholder: "Metformin 1000 mg tablet\nLisinopril 20 mg tablet\nWarfarin 5 mg tablet",
    submit: "Run review",
  },
  patient: {
    title: "Tell us about your medicines",
    meds: "Your medicines (one per line — copy from your bottle labels)",
    medsPlaceholder: "Metformin 1000 mg\nLisinopril 20 mg",
    submit: "Check my medications",
  },
};

function Intake({ role, onAnalyzed, onBack }) {
  const copy = COPY[role] || COPY.clinician;
  const [meds, setMeds] = useState("");
  const [name, setName] = useState("");
  const [age, setAge] = useState("");
  const [sex, setSex] = useState("");
  const [weight, setWeight] = useState("");
  const [pregnant, setPregnant] = useState("unknown");
  const [breastfeeding, setBreastfeeding] = useState("unknown");
  const [conditions, setConditions] = useState("");
  const [allergies, setAllergies] = useState("");
  const [noKnownAllergies, setNoKnownAllergies] = useState(false);
  const [labs, setLabs] = useState({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const ageNum = age ? parseFloat(age) : null;
  const showReproductive =
    sex !== "male" && (ageNum == null || Number.isNaN(ageNum) || ageNum < 55);

  function triState(value) {
    if (value === "yes") return true;
    if (value === "no") return false;
    return null; // "unknown" — never coerced to a definite answer
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const medications = meds
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (medications.length === 0) {
      setError("Add at least one medication.");
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const numericLabs = {};
      for (const [key, raw] of Object.entries(labs)) {
        const value = parseFloat(raw);
        if (!Number.isNaN(value)) numericLabs[key] = value;
      }
      const intake = {
        medications,
        name: name || null,
        age: age ? parseFloat(age) : null,
        sex: sex || null,
        pregnant: showReproductive ? triState(pregnant) : false,
        breastfeeding: showReproductive ? triState(breastfeeding) : false,
        conditions: conditions.split(/[\n,]/).map((c) => c.trim()).filter(Boolean),
        allergies: noKnownAllergies
          ? []
          : allergies.split(/[\n,]/).map((a) => a.trim()).filter(Boolean),
        allergies_reviewed: noKnownAllergies || allergies.trim().length > 0,
        labs: numericLabs,
        weight_kg: weight ? parseFloat(weight) : null,
      };
      onAnalyzed(await analyzeManual(intake));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="intake">
      <button className="link-button" onClick={onBack}>← Back</button>
      <h2>{copy.title}</h2>
      {error && <div className="error-banner">{error}</div>}

      <form onSubmit={handleSubmit} className="intake-form">
        <label className="field">
          <span>{copy.meds} *</span>
          <textarea
            rows={6}
            value={meds}
            onChange={(e) => setMeds(e.target.value)}
            placeholder={copy.medsPlaceholder}
            required
          />
        </label>

        <div className="field-row">
          <label className="field">
            <span>Name</span>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Optional" />
          </label>
          <label className="field">
            <span>Age</span>
            <input
              type="number"
              min="0"
              max="120"
              value={age}
              onChange={(e) => setAge(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Sex</span>
            <select value={sex} onChange={(e) => setSex(e.target.value)}>
              <option value="">Not specified</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
            </select>
          </label>
          <label className="field">
            <span>Weight (kg)</span>
            <input
              type="number"
              min="0"
              step="0.1"
              value={weight}
              onChange={(e) => setWeight(e.target.value)}
            />
          </label>
        </div>

        {showReproductive && (
          <div className="field-row">
            <label className="field">
              <span>Pregnant</span>
              <select value={pregnant} onChange={(e) => setPregnant(e.target.value)}>
                <option value="unknown">Unknown / not sure</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </label>
            <label className="field">
              <span>Breastfeeding</span>
              <select value={breastfeeding} onChange={(e) => setBreastfeeding(e.target.value)}>
                <option value="unknown">Unknown / not sure</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </label>
          </div>
        )}

        <label className="field">
          <span>Diagnoses / conditions (comma or line separated)</span>
          <textarea
            rows={2}
            value={conditions}
            onChange={(e) => setConditions(e.target.value)}
            placeholder="Type 2 diabetes, Hypertension, Atrial fibrillation"
          />
        </label>

        <label className="field">
          <span>Drug allergies</span>
          <textarea
            rows={2}
            value={allergies}
            onChange={(e) => setAllergies(e.target.value)}
            placeholder="Penicillin (rash)"
            disabled={noKnownAllergies}
          />
        </label>
        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={noKnownAllergies}
            onChange={(e) => setNoKnownAllergies(e.target.checked)}
          />
          <span>No known drug allergies</span>
        </label>

        <fieldset className="labs-fieldset">
          <legend>Recent labs (leave blank if unknown — we'll flag what's missing)</legend>
          <div className="field-row">
            {LAB_FIELDS.map((lab) => (
              <label className="field" key={lab.key}>
                <span>
                  {lab.label} {lab.unit && <em className="unit">{lab.unit}</em>}
                </span>
                <input
                  type="number"
                  step="0.1"
                  value={labs[lab.key] ?? ""}
                  onChange={(e) => setLabs({ ...labs, [lab.key]: e.target.value })}
                />
              </label>
            ))}
          </div>
        </fieldset>

        <button type="submit" className="primary-button" disabled={loading}>
          {loading ? "Analyzing…" : copy.submit}
        </button>
      </form>
    </div>
  );
}

export default Intake;
