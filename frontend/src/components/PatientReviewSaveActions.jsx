import PatientClinicianShare from "./PatientClinicianShare";

function PatientReviewSaveActions({
  onRequestSaveReview,
  saveNaming = false,
  saveNameDraft = "",
  onSaveNameDraftChange,
  onConfirmSaveReview,
  onCancelSaveReview,
  reviewSaved = false,
  savedReviewName = "",
  saveLabel = "Save review",
  namingTitle = "Save this review",
  namingHint = "Add a short name so you can find it again in Saved reviews.",
  onPrint,
  onSubmitToClinician,
}) {
  if (!onRequestSaveReview && !onSubmitToClinician) return null;

  if (saveNaming) {
    return (
      <div className="report-embedded-actions no-print">
        <div className="report-save-case-form">
          <div className="report-save-case-intro">
            <h4 className="report-save-case-title">{namingTitle}</h4>
            <p className="muted report-save-case-hint">{namingHint}</p>
          </div>
          <form
            className="report-save-case-row"
            onSubmit={async (event) => {
              event.preventDefault();
              await onConfirmSaveReview?.();
            }}
          >
            <label className="report-save-case-field">
              <span>Name</span>
              <input
                type="text"
                value={saveNameDraft}
                onChange={(event) => onSaveNameDraftChange?.(event.target.value)}
                placeholder="e.g. Blood pressure check · March 2026"
                maxLength={80}
                autoFocus
              />
            </label>
            <div className="report-save-case-buttons">
              <button
                type="button"
                className="secondary-button"
                onClick={onCancelSaveReview}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="primary-button"
                disabled={!saveNameDraft.trim()}
              >
                Save review
              </button>
            </div>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="report-embedded-actions no-print">
      <div className="report-embedded-actions-row">
        {typeof onPrint === "function" && (
          <button type="button" className="secondary-button" onClick={onPrint}>
            Print for your provider
          </button>
        )}
        {onRequestSaveReview && (
          reviewSaved ? (
            <span className="secondary-button report-saved-state" aria-live="polite">
              {savedReviewName ? `Saved · ${savedReviewName}` : "Saved"}
            </span>
          ) : (
            <button
              type="button"
              className="secondary-button"
              onClick={onRequestSaveReview}
            >
              {saveLabel}
            </button>
          )
        )}
      </div>
      {onSubmitToClinician && <PatientClinicianShare onSubmit={onSubmitToClinician} />}
    </div>
  );
}

export default PatientReviewSaveActions;
