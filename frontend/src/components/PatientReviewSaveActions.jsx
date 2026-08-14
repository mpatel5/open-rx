import PatientClinicianShare from "./PatientClinicianShare";
import {
  MEDICATION_ABUSE_ALERT_LABEL,
  MEDICATION_ABUSE_VIEW_REPORT_LABEL,
} from "../lib/medicationAbuseAlert.js";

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
  accountPrompt = false,
  onCreateAccount,
  onSignIn,
  onCancelAccountPrompt,
  onPrint,
  onSubmitToClinician,
  patientToken = null,
  onRequireSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
  onMedicationAbuseAlert = null,
  medicationAbuseAlertCompleted = false,
  medicationAbuseAlertDisabled = false,
}) {
  if (
    !onRequestSaveReview
    && !onSubmitToClinician
    && !onPrint
    && !onMedicationAbuseAlert
  ) {
    return null;
  }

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

  if (accountPrompt) {
    return (
      <div className="report-embedded-actions no-print">
        <div className="report-account-prompt" role="region" aria-label="Save this review">
          <div className="report-save-case-intro">
            <h4 className="report-save-case-title">Create an account to save this review?</h4>
            <p className="muted report-save-case-hint">
              Your current review will stay here while you create an account or sign in.
            </p>
          </div>
          <div className="report-account-prompt-actions">
            <button
              type="button"
              className="primary-button"
              onClick={() => onCreateAccount?.()}
            >
              Create account
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={() => onSignIn?.()}
            >
              Sign in
            </button>
            <button
              type="button"
              className="link-button"
              onClick={() => onCancelAccountPrompt?.()}
            >
              Not now
            </button>
          </div>
        </div>
      </div>
    );
  }

  const abuseLabel = medicationAbuseAlertCompleted
    ? MEDICATION_ABUSE_VIEW_REPORT_LABEL
    : MEDICATION_ABUSE_ALERT_LABEL;

  return (
    <div className="report-embedded-actions no-print">
      <div className="report-embedded-actions-row">
        {typeof onMedicationAbuseAlert === "function" && (
          <button
            type="button"
            className={
              medicationAbuseAlertCompleted
                ? "secondary-button"
                : "secondary-button medication-abuse-alert-button--alert"
            }
            disabled={medicationAbuseAlertDisabled}
            onClick={onMedicationAbuseAlert}
            aria-label={abuseLabel}
          >
            {abuseLabel}
          </button>
        )}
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
      {onSubmitToClinician && !reviewSaved && (
        <p className="report-send-hint" role="note">
          Save this report first. You can then send the saved report to one clinician.
        </p>
      )}
      {onSubmitToClinician && reviewSaved && (
        <div className="report-send-next-step">
          {!existingSubmission && (
            <div>
              <strong>Next step</strong>
              <p>Send this saved report to a clinician for review.</p>
            </div>
          )}
          <PatientClinicianShare
            onSubmit={onSubmitToClinician}
            patientToken={patientToken}
            onSignIn={onRequireSignIn}
            existingSubmission={existingSubmission}
            onViewInbox={onViewInbox}
          />
        </div>
      )}
    </div>
  );
}

export default PatientReviewSaveActions;
