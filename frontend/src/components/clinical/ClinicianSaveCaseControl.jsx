import { useEffect, useState } from "react";
import { clinicianCaseLabel } from "../../lib/clinicianCases";

export default function ClinicianSaveCaseControl({
  report,
  intakeProfile = null,
  caseId = null,
  savedName = "",
  caseSaved = false,
  saving = false,
  onSave,
  onArchive,
  className = "",
}) {
  const [saveNaming, setSaveNaming] = useState(false);
  const [saveNameDraft, setSaveNameDraft] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!saveNaming) {
      setSaveNameDraft(savedName || "");
    }
  }, [savedName, saveNaming]);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(""), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function openSaveNaming() {
    setSaveNameDraft(savedName || clinicianCaseLabel(report, intakeProfile));
    setSaveNaming(true);
    setNotice("");
  }

  async function confirmSave(event) {
    event.preventDefault();
    const name = saveNameDraft.trim();
    if (!name || !onSave || !report || !caseId) return;
    try {
      const entry = await onSave({
        id: caseId,
        name,
        analysis: report,
        intakeProfile: intakeProfile || report.intakeProfile || null,
      });
      setSaveNaming(false);
      setNotice(`Saved “${entry?.name || name}”.`);
    } catch (err) {
      setNotice(err?.message || "Could not save this review.");
    }
  }

  if (!report || !caseId || !onSave) {
    return null;
  }

  return (
    <div className={`cmc-save-case-control${className ? ` ${className}` : ""}`}>
      {saveNaming ? (
        <form className="cmc-save-case-form" onSubmit={confirmSave}>
          <label className="cmc-save-case-field">
            <span className="muted">Review name</span>
            <input
              type="text"
              value={saveNameDraft}
              onChange={(event) => setSaveNameDraft(event.target.value)}
              placeholder="e.g. 78F warfarin polypharmacy"
              maxLength={80}
              autoFocus
              disabled={saving}
            />
          </label>
          <div className="cmc-save-case-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={() => setSaveNaming(false)}
              disabled={saving}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="primary-button"
              disabled={!saveNameDraft.trim() || saving}
            >
              {saving ? "Saving…" : "Save name"}
            </button>
          </div>
        </form>
      ) : (
        <div className="cmc-save-case-actions">
          {caseSaved && savedName && (
            <span className="cmc-save-case-current muted">{savedName}</span>
          )}
          <button
            type="button"
            className="secondary-button"
            onClick={openSaveNaming}
            disabled={saving}
          >
            {caseSaved ? "Rename" : "Save review"}
          </button>
          {caseSaved && onArchive && (
            <button
              type="button"
              className="secondary-button cmc-save-case-delete"
              onClick={onArchive}
              disabled={saving}
            >
              Archive
            </button>
          )}
        </div>
      )}
      {notice && (
        <p className="cmc-save-case-notice muted" role="status">{notice}</p>
      )}
    </div>
  );
}
