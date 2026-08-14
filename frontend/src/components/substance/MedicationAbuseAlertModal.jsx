import { useEffect, useState } from "react";
import ScreeningSessionFlow from "./ScreeningSessionFlow.jsx";
import NidaResultCard from "./NidaResultCard.jsx";
import FormProgressBar from "../FormProgressBar.jsx";
import {
  completedScreeningPresentation,
  usesFullScreenStepper,
} from "../../lib/substanceScreening";
import { buildTapsNidaResultCards } from "../../lib/tapsNidaResultCards.js";
import {
  medicationAbuseAlertPresentation,
  MEDICATION_ABUSE_ALERT_LABEL,
  TAPS_INSTRUMENT_ID,
} from "../../lib/medicationAbuseAlert.js";

function MedicationAbuseResultView({ result, onClose, onRetake, audience = "patient" }) {
  const card = completedScreeningPresentation(result);
  const nidaCards = buildTapsNidaResultCards(card || result, audience);
  const isPatient = audience !== "clinician";
  if (!card && !nidaCards.length) {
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
    ? (nidaCards[0]?.disclaimer
      || card?.disclaimer
      || "This screening is not a diagnosis and does not replace advice from your healthcare professional.")
    : (nidaCards[0]?.disclaimer
      || "Screening results are not a diagnosis and require clinical interpretation.");

  return (
    <div className="medication-abuse-alert-result" aria-live="polite">
      <div className="screening-flow-progress">
        <FormProgressBar
          title={MEDICATION_ABUSE_ALERT_LABEL}
          phaseLabel="Complete"
          percent={100}
          detail="Screening complete"
          ariaLabel={`${MEDICATION_ABUSE_ALERT_LABEL} progress: Complete`}
        />
      </div>

      <header className="medication-abuse-alert-result-header">
        <div>
          <h3>
            {isPatient
              ? (card?.title || "Your screening results")
              : "TAPS screening results"}
          </h3>
          {card?.instrumentLabel ? <p className="muted">{card.instrumentLabel}</p> : null}
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={onClose}
          aria-label="Close"
        >
          Close
        </button>
      </header>

      {isPatient && card?.summary ? (
        <p className="patient-screening-result-summary">{card.summary}</p>
      ) : null}

      {nidaCards.length ? (
        <div
          className="taps-nida-result-list"
          aria-label={isPatient ? "Your screening results by substance" : "TAPS risk levels by substance"}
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

      <p className="muted">{disclaimer}</p>

      <div className="patient-screening-tool-actions">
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
