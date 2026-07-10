import { useMemo, useState } from "react";
import { draftNote } from "../api";

const NOTE_TYPES = [
  { id: "pharmacist-soap", label: "Pharmacist SOAP" },
  { id: "physician-soap", label: "Physician SOAP" },
  { id: "patient-education", label: "Patient education" },
];

function NoteBuilder({ report, onBack }) {
  const medsWithFindings = useMemo(() => {
    const seen = new Set();
    const meds = [];
    for (const action of report.summary?.actions || []) {
      const med = action.medication;
      if (med && !seen.has(med)) {
        seen.add(med);
        meds.push(med);
      }
    }
    return meds;
  }, [report]);

  const [noteType, setNoteType] = useState("pharmacist-soap");
  const [selected, setSelected] = useState(() => new Set(medsWithFindings));
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [polishing, setPolishing] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);

  function toggleMed(med) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(med)) next.delete(med);
      else next.add(med);
      return next;
    });
  }

  async function generate({ polish = false } = {}) {
    setError(null);
    if (polish) setPolishing(true);
    else setLoading(true);
    try {
      const allSelected = selected.size === medsWithFindings.length;
      const response = await draftNote({
        result: report.result,
        noteType,
        selectedMedications: allSelected ? null : [...selected],
        polish,
      });
      setNote(response.draft);
      if (polish && !response.polished) {
        setError("AI polish unavailable — showing the deterministic draft.");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setPolishing(false);
    }
  }

  function download() {
    const blob = new Blob([note], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `openrx-${noteType}-${new Date().toISOString().slice(0, 10)}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(note);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy to clipboard.");
    }
  }

  return (
    <div className="note-builder">
      <button className="link-button" onClick={onBack}>← Back to findings</button>
      <h2>Assessment &amp; note builder</h2>
      <p className="muted">
        The draft is assembled from the deterministic review — every statement is
        traceable to a finding. AI polish only rewords; it never adds content.
      </p>

      {error && <div className="error-banner">{error}</div>}

      <div className="note-controls">
        <div className="note-types">
          {NOTE_TYPES.map((type) => (
            <button
              key={type.id}
              className={`chip ${noteType === type.id ? "chip--active" : ""}`}
              onClick={() => setNoteType(type.id)}
            >
              {type.label}
            </button>
          ))}
        </div>

        {medsWithFindings.length > 0 && (
          <div className="note-med-select">
            <p className="muted">Include findings for:</p>
            {medsWithFindings.map((med) => (
              <label key={med} className="checkbox-field">
                <input
                  type="checkbox"
                  checked={selected.has(med)}
                  onChange={() => toggleMed(med)}
                />
                <span>{med}</span>
              </label>
            ))}
          </div>
        )}

        <div className="note-buttons">
          <button className="primary-button" onClick={() => generate()} disabled={loading || polishing}>
            {loading ? "Drafting…" : note ? "Regenerate draft" : "Generate draft"}
          </button>
          <button
            className="secondary-button"
            onClick={() => generate({ polish: true })}
            disabled={loading || polishing || !report.llm_available}
            title={report.llm_available ? "" : "LLM not configured"}
          >
            {polishing ? "Polishing…" : "Draft + AI polish"}
          </button>
        </div>
      </div>

      {note && (
        <>
          <textarea
            className="note-editor"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            rows={24}
            spellCheck={false}
          />
          <div className="note-buttons">
            <button className="primary-button" onClick={download}>Download .txt</button>
            <button className="secondary-button" onClick={copy}>
              {copied ? "Copied ✓" : "Copy to clipboard"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

export default NoteBuilder;
