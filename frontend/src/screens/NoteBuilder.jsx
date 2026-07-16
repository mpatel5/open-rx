import { useMemo, useState } from "react";
import { draftNote, streamPolishNote } from "../api";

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
  const [deterministicDraft, setDeterministicDraft] = useState("");
  const [polishedDraft, setPolishedDraft] = useState("");
  const [view, setView] = useState("deterministic"); // deterministic | polished
  const [loading, setLoading] = useState(false);
  const [polishing, setPolishing] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);

  const hasNote = Boolean(deterministicDraft);
  const hasPolished = Boolean(polishedDraft);
  const displayNote = view === "polished" && hasPolished ? polishedDraft : deterministicDraft;
  const statusLabel = view === "polished" && hasPolished ? "AI-Polished" : "Deterministic Draft";

  function toggleMed(med) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(med)) next.delete(med);
      else next.add(med);
      return next;
    });
  }

  async function generateClinicalNote() {
    setError(null);
    setLoading(true);
    try {
      const allSelected = selected.size === medsWithFindings.length;
      const response = await draftNote({
        result: report.result,
        noteType,
        selectedMedications: allSelected ? null : [...selected],
        polish: false,
      });
      setDeterministicDraft(response.draft);
      setPolishedDraft("");
      setView("deterministic");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function polishWithAi() {
    if (!deterministicDraft || !report.llm_available) return;
    setError(null);
    setPolishing(true);
    setPolishedDraft("");
    setView("polished");
    try {
      const full = await streamPolishNote(deterministicDraft, {
        onDelta: (_delta, soFar) => setPolishedDraft(soFar),
      });
      if (!full.trim()) {
        setError("AI polish unavailable — deterministic draft unchanged.");
        setView("deterministic");
        setPolishedDraft("");
      }
    } catch (err) {
      setError(err.message);
      setView("deterministic");
      setPolishedDraft("");
    } finally {
      setPolishing(false);
    }
  }

  function onEdit(value) {
    if (view === "polished" && hasPolished) {
      setPolishedDraft(value);
    } else {
      setDeterministicDraft(value);
      // Editing the source draft invalidates a prior polish.
      if (hasPolished) setPolishedDraft("");
    }
  }

  function download() {
    const blob = new Blob([displayNote], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const suffix = view === "polished" && hasPolished ? "ai-polished" : "deterministic";
    link.download = `openrx-${noteType}-${suffix}-${new Date().toISOString().slice(0, 10)}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(displayNote);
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
        The clinical note is generated from this review&apos;s findings. AI polish is
        optional and only improves readability — it does not add clinical content.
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
          <button
            className="primary-button"
            onClick={generateClinicalNote}
            disabled={loading || polishing}
          >
            {loading
              ? "Generating…"
              : hasNote
                ? "Regenerate Clinical Note"
                : "Generate Clinical Note"}
          </button>
        </div>
      </div>

      {hasNote && (
        <div className="clinical-note">
          <div className="clinical-note-header">
            <h3>Clinical Note</h3>
            <span
              className={`note-status-badge ${
                view === "polished" && hasPolished
                  ? "note-status-badge--polished"
                  : "note-status-badge--deterministic"
              }`}
            >
              {statusLabel}
            </span>
          </div>

          <textarea
            className="note-editor"
            value={displayNote}
            onChange={(e) => onEdit(e.target.value)}
            rows={24}
            spellCheck={false}
          />

          <div className="note-buttons">
            {view === "deterministic" && (
              <button
                className="secondary-button"
                onClick={polishWithAi}
                disabled={polishing || loading || !report.llm_available}
                title={
                  report.llm_available
                    ? "Improve readability only — no new clinical content"
                    : "AI polish is not configured"
                }
              >
                {polishing ? "Polishing…" : "Polish with AI"}
              </button>
            )}
            {hasPolished && view === "polished" && (
              <button
                className="secondary-button"
                onClick={() => setView("deterministic")}
                disabled={polishing || loading}
              >
                View Deterministic Version
              </button>
            )}
            {hasPolished && view === "deterministic" && (
              <button
                className="secondary-button"
                onClick={() => setView("polished")}
                disabled={polishing || loading}
              >
                View AI-Polished Version
              </button>
            )}
            <button className="primary-button" onClick={download}>Download .txt</button>
            <button className="secondary-button" onClick={copy}>
              {copied ? "Copied ✓" : "Copy to clipboard"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default NoteBuilder;
