import { useEffect, useState } from "react";
import ScreeningSessionFlow from "./ScreeningSessionFlow.jsx";
import AssistStyleFeedbackReport from "./AssistStyleFeedbackReport.jsx";
import NidaResultCard from "./NidaResultCard.jsx";
import PatientClinicianShare from "../PatientClinicianShare.jsx";
import FormProgressBar from "../FormProgressBar.jsx";
import {
  completedScreeningPresentation,
  usesFullScreenStepper,
} from "../../lib/substanceScreening";
import { buildAssistStylePatientFeedback } from "../../lib/assistStylePatientFeedback.js";
import { buildTapsNidaResultCards } from "../../lib/tapsNidaResultCards.js";
import {
  medicationAbuseAlertPresentation,
  MEDICATION_ABUSE_ALERT_LABEL,
  TAPS_INSTRUMENT_ID,
} from "../../lib/medicationAbuseAlert.js";

const PRINT_FEEDBACK_BODY_CLASS = "print-assist-feedback";

function printFeedbackReport() {
  document.body.classList.add(PRINT_FEEDBACK_BODY_CLASS);
  const cleanup = () => {
    document.body.classList.remove(PRINT_FEEDBACK_BODY_CLASS);
    window.removeEventListener("afterprint", cleanup);
  };
  window.addEventListener("afterprint", cleanup);
  // Fallback if afterprint does not fire in some browsers.
  window.setTimeout(cleanup, 2000);
  window.print();
}

function FeedbackReportActions({
  onPrint,
  onSubmitToClinician,
  onRequestSaveReview,
  reviewSaved = false,
  patientToken = null,
  onRequireSignIn = null,
  onCreateAccount = null,
  onSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
}) {
  const canPrint = typeof onPrint === "function";
  const isGuest = !patientToken;
  const canSend = !isGuest && typeof onSubmitToClinician === "function";
  const canSave = typeof onRequestSaveReview === "function";
  const canCreateAccount = typeof onCreateAccount === "function";
  const canSignIn = typeof onSignIn === "function" || typeof onRequireSignIn === "function";
  const startSignIn = typeof onSignIn === "function" ? onSignIn : onRequireSignIn;

  if (!canPrint && !canSend && !canSave && !canCreateAccount && !canSignIn) return null;

  return (
    <div className="assist-feedback-actions no-print" aria-label="Feedback report actions">
      <div className="assist-feedback-actions-row">
        {canPrint ? (
          <button type="button" className="secondary-button" onClick={onPrint}>
            Print this report
          </button>
        ) : null}

        {/* Guests must create an account (or sign in) before clinician handoff. */}
        {isGuest && canCreateAccount ? (
          <button type="button" className="primary-button" onClick={onCreateAccount}>
            Create an account to send to your doctor
          </button>
        ) : null}
        {isGuest && canSignIn ? (
          <button type="button" className="secondary-button" onClick={startSignIn}>
            Sign in to send
          </button>
        ) : null}

        {/* Signed-in patients: save first, then send. */}
        {canSend && reviewSaved ? (
          <PatientClinicianShare
            onSubmit={onSubmitToClinician}
            triggerLabel="Send to your doctor"
            patientToken={patientToken}
            onSignIn={onRequireSignIn}
            existingSubmission={existingSubmission}
            onViewInbox={onViewInbox}
          />
        ) : null}
        {canSend && !reviewSaved && canSave ? (
          <button type="button" className="primary-button" onClick={onRequestSaveReview}>
            Save to send to your doctor
          </button>
        ) : null}
      </div>

      {isGuest ? (
        <p className="muted assist-feedback-send-hint" role="note">
          Guests can print this report. To send it to a clinician, create an account or sign in first —
          your current review will be kept, then you can save and send it.
        </p>
      ) : null}
      {canSend && !reviewSaved ? (
        <p className="muted assist-feedback-send-hint" role="note">
          Save this medication review first, then you can send it (including this screening) to one clinician.
        </p>
      ) : null}
    </div>
  );
}

function MedicationAbuseResultView({
  result,
  onClose,
  onRetake,
  audience = "patient",
  onPrint = null,
  onSubmitToClinician = null,
  onRequestSaveReview = null,
  reviewSaved = false,
  patientToken = null,
  onRequireSignIn = null,
  onCreateAccount = null,
  onSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
}) {
  const card = completedScreeningPresentation(result);
  const isPatient = audience !== "clinician";
  const patientFeedback = isPatient
    ? buildAssistStylePatientFeedback(card || result)
    : null;
  const nidaCards = isPatient
    ? []
    : buildTapsNidaResultCards(card || result, "clinician");

  if (
    !card
    && !(isPatient ? patientFeedback?.substances?.length : nidaCards.length)
  ) {
    return (
      <div className="medication-abuse-alert-result">
        <p className="muted">No screening result is available yet.</p>
        <button type="button" className="primary-button" onClick={onClose}>
          Close
        </button>
      </div>
    );
  }

  const disclaimer = isPatient
    ? (patientFeedback?.disclaimer
      || card?.disclaimer
      || "This screening is not a diagnosis and does not replace advice from your healthcare professional.")
    : (nidaCards[0]?.disclaimer
      || "Screening results are not a diagnosis and require clinical interpretation.");

  const handlePrint = typeof onPrint === "function"
    ? onPrint
    : (isPatient ? printFeedbackReport : null);

  return (
    <div className="medication-abuse-alert-result" aria-live="polite">
      <div className="screening-flow-progress no-print">
        <FormProgressBar
          title={MEDICATION_ABUSE_ALERT_LABEL}
          phaseLabel="100%"
          percent={100}
          ariaLabel={`${MEDICATION_ABUSE_ALERT_LABEL} progress 100 percent`}
        />
      </div>

      <div className="assist-feedback-print-root">
        <header className="medication-abuse-alert-result-header">
          <div>
            <h3>
              {isPatient
                ? (patientFeedback?.title || card?.title || "Your screening results")
                : "TAPS screening results"}
            </h3>
            {isPatient && patientFeedback?.subtitle ? (
              <p className="muted">{patientFeedback.subtitle}</p>
            ) : card?.instrumentLabel ? (
              <p className="muted">{card.instrumentLabel}</p>
            ) : null}
          </div>
          <button
            type="button"
            className="secondary-button no-print"
            onClick={onClose}
            aria-label="Close"
          >
            Close
          </button>
        </header>

        {isPatient ? (
          <AssistStyleFeedbackReport report={patientFeedback} />
        ) : nidaCards.length ? (
          <div
            className="taps-nida-result-list"
            aria-label="TAPS risk levels by substance"
          >
            {nidaCards.map((nidaCard) => (
              <NidaResultCard key={nidaCard.id} card={nidaCard} />
            ))}
          </div>
        ) : (
          <>
            {card?.summary ? <p className="patient-screening-result-summary">{card.summary}</p> : null}
            {card?.recommendedNextStep ? <p>{card.recommendedNextStep}</p> : null}
          </>
        )}

        {!isPatient ? <p className="muted">{disclaimer}</p> : null}
      </div>

      {isPatient ? (
        <FeedbackReportActions
          onPrint={handlePrint}
          onSubmitToClinician={onSubmitToClinician}
          onRequestSaveReview={onRequestSaveReview
            ? () => {
              onClose?.();
              onRequestSaveReview();
            }
            : null}
          reviewSaved={reviewSaved}
          patientToken={patientToken}
          onRequireSignIn={onRequireSignIn
            ? () => {
              onClose?.();
              onRequireSignIn();
            }
            : null}
          onCreateAccount={onCreateAccount
            ? () => {
              onClose?.();
              onCreateAccount();
            }
            : null}
          onSignIn={onSignIn
            ? () => {
              onClose?.();
              onSignIn();
            }
            : null}
          existingSubmission={existingSubmission}
          onViewInbox={onViewInbox
            ? () => {
              onClose?.();
              onViewInbox();
            }
            : null}
        />
      ) : null}

      <div className="patient-screening-tool-actions no-print">
        {typeof onRetake === "function" ? (
          <button type="button" className="secondary-button" onClick={onRetake}>
            Retake screening
          </button>
        ) : null}
        <button type="button" className="primary-button" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}

/**
 * Medication Abuse Alert popup: expanding TAPS questionnaire + inline report.
 * @param {"patient"|"clinician"} [audience="patient"]
 */
export default function MedicationAbuseAlertModal({
  open,
  onClose,
  guestSessionId,
  clinicianReviewId = null,
  completedResult = null,
  onCompleted,
  audience = "patient",
  onPrint = null,
  onSubmitToClinician = null,
  onRequestSaveReview = null,
  reviewSaved = false,
  patientToken = null,
  onRequireSignIn = null,
  onCreateAccount = null,
  onSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
}) {
  const [forceRetake, setForceRetake] = useState(false);
  const [localResult, setLocalResult] = useState(null);

  useEffect(() => {
    if (!open) {
      setForceRetake(false);
      setLocalResult(null);
    }
  }, [open]);

  if (!open) return null;

  const presentation = medicationAbuseAlertPresentation();
  const effectiveResult = localResult || completedResult;
  const showResult = Boolean(effectiveResult) && !forceRetake;
  const resolvedAudience = audience === "clinician" ? "clinician" : "patient";

  return (
    <div className="screening-flow-overlay medication-abuse-alert-overlay">
      {showResult ? (
        <div
          className="screening-flow screening-flow--modal medication-abuse-alert-dialog"
          role="dialog"
          aria-modal="true"
          aria-label={presentation.title}
        >
          <MedicationAbuseResultView
            result={effectiveResult}
            audience={resolvedAudience}
            onClose={onClose}
            onPrint={onPrint || (resolvedAudience === "patient" ? printFeedbackReport : null)}
            onSubmitToClinician={onSubmitToClinician}
            onRequestSaveReview={onRequestSaveReview}
            reviewSaved={reviewSaved}
            patientToken={patientToken}
            onRequireSignIn={onRequireSignIn}
            onCreateAccount={onCreateAccount}
            onSignIn={onSignIn}
            existingSubmission={existingSubmission}
            onViewInbox={onViewInbox}
            onRetake={resolvedAudience === "patient" ? () => {
              setForceRetake(true);
              setLocalResult(null);
            } : null}
          />
        </div>
      ) : (
        <ScreeningSessionFlow
          instrumentId={TAPS_INSTRUMENT_ID}
          guestSessionId={guestSessionId}
          clinicianReviewId={clinicianReviewId}
          presentation={presentation}
          mode={usesFullScreenStepper() ? "fullscreen" : "modal"}
          onClose={() => {
            setForceRetake(false);
            onClose?.();
          }}
          onCompleted={(payload) => {
            const result = payload?.screening_result || null;
            setLocalResult(result);
            setForceRetake(false);
            onCompleted?.(result);
          }}
        />
      )}
    </div>
  );
}

export { MedicationAbuseResultView };
