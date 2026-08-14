import { useEffect, useMemo, useState } from "react";
import { draftNote, streamPolishNote } from "../api";
import { printWithBodyClass } from "../lib/printDocument.js";

const PRINT_BODY_CLASS = "print-clinician-note";

const CLINICIAN_NOTE_TYPES = [
  { id: "clinical-note", label: "Clinical Note", featured: true },
  { id: "assessment-plan", label: "Assessment & Plan" },
  { id: "clinical-summary", label: "Clinical Summary" },
];

const PHARMACIST_NOTE_TYPES = [
  { id: "mtm-note", label: "Medication Therapy Management (MTM) Note" },
  { id: "medication-review", label: "Medication Review" },
  { id: "pharmacist-soap", label: "Pharmacist SOAP" },
];

const ALL_NOTE_TYPES = [...CLINICIAN_NOTE_TYPES, ...PHARMACIST_NOTE_TYPES];

function noteTypeLabel(noteType) {
  return ALL_NOTE_TYPES.find((type) => type.id === noteType)?.label || "Note";
}

function NoteBuilder({
  report,
  onBack,
  onHasNoteChange,
  onSendToPatient,
  submission = null,
  embedded = false,
}) {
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

  const [noteType, setNoteType] = useState("clinical-note");
  const [selected, setSelected] = useState(() => new Set(medsWithFindings));
  const [deterministicDraft, setDeterministicDraft] = useState(
    () => submission?.completionNote || "",
  );
  const [polishedDraft, setPolishedDraft] = useState("");
  const [view, setView] = useState("deterministic");
  const [loading, setLoading] = useState(false);
  const [polishing, setPolishing] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(submission?.status === "completed");

  const hasNote = Boolean(deterministicDraft);
  const hasPolished = Boolean(polishedDraft);
  const displayNote = view === "polished" && hasPolished ? polishedDraft : deterministicDraft;
  const statusLabel = sent
    ? "Completed clinician note"
    : view === "polished" && hasPolished
      ? "AI-Polished"
      : "Deterministic Draft";
  const generateLabel = hasNote ? "Regenerate" : "Generate";

  useEffect(() => {
    onHasNoteChange?.(hasNote);
  }, [hasNote, onHasNoteChange]);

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

  async function sendToPatient() {
    if (!displayNote.trim() || !onSendToPatient) return;
    setError(null);
    setSending(true);
    try {
      await onSendToPatient(displayNote.trim());
      setSent(true);
    } catch (err) {
      setError(err?.message || "Could not send this review to the patient.");
    } finally {
      setSending(false);
    }
  }

  function renderNoteTypeGroup(title, types) {
    return (
      <div className="note-type-group">
        <p className="note-type-group-title">{title}</p>
        <div className="note-types">
          {types.map((type) => (
            <button
              key={type.id}
              type="button"
              className={`chip ${noteType === type.id ? "chip--active" : ""}`}
              onClick={() => setNoteType(type.id)}
            >
              {type.featured ? `${type.label} ★` : type.label}
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className={`note-builder${embedded ? " note-builder--embedded" : ""}`}>
      {!embedded && (
        <div className="note-builder-toolbar no-print">
          <button className="link-button" type="button" onClick={onBack}>
            ← Back to findings
          </button>
        </div>
      )}
      {!embedded && (
        <>
          <h2>Assessment &amp; note builder</h2>
          <p className="muted">
            Notes are generated from this review&apos;s findings. AI polish is optional and only
            improves readability — it does not add clinical content.
          </p>
        </>
      )}
      {embedded && (
        <>
          <h3 className="note-builder-embedded-title">Clinical note</h3>
          <p className="muted">
            Generated from this review&apos;s findings. AI polish is optional and only
            improves readability.
          </p>
        </>
      )}

      {error && <div className="error-banner">{error}</div>}

      <div className="note-controls no-print">
        {renderNoteTypeGroup("For clinicians", CLINICIAN_NOTE_TYPES)}
        {renderNoteTypeGroup("For pharmacists", PHARMACIST_NOTE_TYPES)}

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

        <div className="note-buttons no-print">
          <button
            type="button"
            className="primary-button"
            onClick={generateClinicalNote}
            disabled={loading || polishing}
          >
            {loading
              ? "Generating…"
              : `${generateLabel} ${noteTypeLabel(noteType)}`}
          </button>
        </div>
      </div>

      <div className="clinical-note clinician-note-print-root">
          <div className="clinical-note-header">
            <h3>{noteTypeLabel(noteType)}</h3>
            <span
              className={`note-status-badge no-print ${
                view === "polished" && hasPolished
                  ? "note-status-badge--polished"
                  : "note-status-badge--deterministic"
              }`}
            >
              {statusLabel}
            </span>
          </div>

          <textarea
            className="note-editor no-print"
            value={displayNote}
            onChange={(e) => onEdit(e.target.value)}
            rows={24}
            spellCheck={false}
            placeholder="Write your review note here, or generate a draft above…"
          />
          <pre className="note-editor-print print-only" aria-hidden="true">{displayNote}</pre>

          <div className="note-buttons no-print">
            {view === "deterministic" && (
              <button
                type="button"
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
                type="button"
                className="secondary-button"
                onClick={() => setView("deterministic")}
                disabled={polishing || loading}
              >
                View Deterministic Version
              </button>
            )}
            {hasPolished && view === "deterministic" && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => setView("polished")}
                disabled={polishing || loading}
              >
                View AI-Polished Version
              </button>
            )}
            {hasNote && (
              <>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
                >
                  Print
                </button>
                <button type="button" className="secondary-button" onClick={download}>Download .txt</button>
                <button type="button" className="secondary-button" onClick={copy}>
                  {copied ? "Copied ✓" : "Copy to clipboard"}
                </button>
              </>
            )}
            {onSendToPatient && !sent && (
              <button
                type="button"
                className="primary-button"
                onClick={sendToPatient}
                disabled={!displayNote.trim() || sending}
              >
                {sending ? "Sending…" : "Send to patient and complete review"}
              </button>
            )}
          </div>
          {sent && (
            <p className="success-banner" role="status">
              Review completed. The patient received your note in chat and as a downloadable PDF.
            </p>
          )}
          {submission && !onSendToPatient && !sent && (
            <p className="muted">Accept this review in Inbox before sending a completed note.</p>
          )}
        </div>
    </div>
  );
}

export default NoteBuilder;
