import { useMemo, useState } from "react";
import {
  applyLabsToProfile,
  documentedLabsFromReport,
  intakeProfileFromReport,
  labFieldMeta,
  missingLabsFromReport,
} from "../lib/missingLabs";

function MissingLabsPanel({ report, intakeProfile, onRerun, busy = false }) {
  const missingLabs = useMemo(() => missingLabsFromReport(report), [report]);
  const documentedLabs = useMemo(() => documentedLabsFromReport(report), [report]);
  const [editing, setEditing] = useState(false);
  const [labDraft, setLabDraft] = useState({});
  const [error, setError] = useState(null);

  if (!missingLabs.length) {
    return null;
  }

  const blocked = report?.summary?.data_quality?.blocked_analyses || [];

  function startEdit() {
    const documentedByLab = new Map(
      documentedLabs.map((item) => [item.lab, item.value]),
    );
    const draft = {};
    for (const item of missingLabs) {
      const value = documentedByLab.get(item.lab);
      draft[item.lab] = value != null && value !== "" ? String(value) : "";
    }
    setLabDraft(draft);
    setError(null);
    setEditing(true);
  }

  async function saveLabs() {
    setError(null);
    try {
      const baseProfile = intakeProfileFromReport(report, intakeProfile);
      const nextProfile = applyLabsToProfile(baseProfile, labDraft);
      await onRerun?.(nextProfile);
      setEditing(false);
    } catch (err) {
      setError(err.message || "Could not update analysis.");
    }
  }

  return (
    <section className="missing-labs-panel" aria-label="Missing labs">
      <div className="missing-labs-header">
        <div>
          <h2>Missing labs</h2>
          <p className="muted">
            These labs are needed for a complete assessment. Enter results when available,
            then update the analysis.
          </p>
          {blocked.length > 0 && (
            <p className="missing-labs-blocked muted">
              Not fully assessed: {blocked.join(", ")}
            </p>
          )}
        </div>
        {!editing && (
          <button type="button" className="secondary-button" onClick={startEdit} disabled={busy}>
            Edit
          </button>
        )}
      </div>

      {!editing ? (
        <ul className="missing-labs-list">
          {missingLabs.map((item) => (
            <li key={item.lab}>
              <span className="missing-labs-label">{item.label}</span>
              {item.reason && <span className="muted missing-labs-reason">{item.reason}</span>}
            </li>
          ))}
        </ul>
      ) : (
        <div className="missing-labs-editor">
          <div className="intake-lab-grid">
            {missingLabs.map((item) => {
              const meta = labFieldMeta(item.lab);
              return (
                <label key={item.lab} className="lab-enter-field">
                  <span>
                    {meta.label}
                    {meta.unit ? ` (${meta.unit})` : ""}
                  </span>
                  {item.reason && <span className="lab-enter-why muted">{item.reason}</span>}
                  <input
                    type="number"
                    step="any"
                    inputMode="decimal"
                    value={labDraft[item.lab] ?? ""}
                    disabled={busy}
                    placeholder={meta.label}
                    onChange={(e) => setLabDraft((prev) => ({
                      ...prev,
                      [item.lab]: e.target.value,
                    }))}
                  />
                </label>
              );
            })}
          </div>
          {error && <div className="error-banner">{error}</div>}
          <div className="missing-labs-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={() => setEditing(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="primary-button"
              onClick={() => void saveLabs()}
              disabled={busy}
            >
              {busy ? "Updating…" : "Update analysis"}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

export default MissingLabsPanel;
