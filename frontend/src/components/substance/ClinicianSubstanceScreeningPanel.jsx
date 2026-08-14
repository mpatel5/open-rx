import { useState } from "react";
import { clinicianOfferScreening } from "../../api";
import { buildTapsNidaResultCards } from "../../lib/tapsNidaResultCards.js";
import NidaResultCard from "./NidaResultCard.jsx";
import AssistStyleFeedbackReport from "./AssistStyleFeedbackReport.jsx";
import AssistStyleClinicianInterviewModal from "./AssistStyleClinicianInterviewModal.jsx";

function DimensionResultList({ results }) {
  if (!results?.length) return null;
  return (
    <ul className="clinician-screening-dimensions">
      {results.map((entry) => (
        <li key={entry.dimension_id}>
          <strong>{entry.dimension_id}</strong>
          {": "}
          {entry.nida_category || entry.status || "—"}
          {entry.score != null ? ` (score ${entry.score})` : ""}
        </li>
      ))}
    </ul>
  );
}

function FurtherAssessmentList({ actions }) {
  if (!actions?.length) return null;
  return (
    <div className="clinician-screening-actions">
      <p>
        <strong>Recommended clinician actions</strong>
        {" "}
        <span className="muted">(separate from NIDA category)</span>
      </p>
      <ul>
        {actions.map((action) => (
          <li key={`${action.dimension_id}-${action.score}`}>
            <strong>{action.dimension_id}</strong>
            {action.nida_category ? ` — NIDA category: ${action.nida_category}` : null}
            <div>{action.action}</div>
            {action.provenance?.authority ? (
              <p className="muted">
                Provenance: {action.provenance.authority}
                {action.provenance.publication ? `; ${action.provenance.publication}` : ""}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function ClinicianSubstanceScreeningPanel({
  report,
  clinicianReviewId = null,
  patientId = null,
  guestSessionId = null,
  onOfferComplete = null,
}) {
  const [expanded, setExpanded] = useState(false);
  const [showTechnical, setShowTechnical] = useState(false);
  const [offerBusy, setOfferBusy] = useState(false);
  const [offerMessage, setOfferMessage] = useState("");
  const [offerError, setOfferError] = useState("");
  const [assistInterviewOpen, setAssistInterviewOpen] = useState(false);
  const [assistFeedback, setAssistFeedback] = useState(null);
  const screeningResults = report?.screening_results || [];
  const screeningOptions = report?.screening_options || [];
  const tapsOption =
    screeningOptions.find((option) => option.instrument_id === "inst_nida_taps_v1")
    || screeningOptions[0]
    || null;

  const panelTitle =
    tapsOption?.clinician_presentation?.title
    || tapsOption?.title
    || "Substance use screening";
  const optionPresentation = tapsOption?.clinician_presentation || {};
  const hasDecline = screeningResults.some((entry) => entry.status === "declined");
  const offerKind = hasDecline ? "reoffer" : "initial_offer";
  const offerLabel = hasDecline ? "Re-offer TAPS" : "Offer TAPS";
  const canOffer = Boolean(
    tapsOption?.instrument_id
    && (clinicianReviewId || patientId || guestSessionId),
  );

  async function handleOffer() {
    if (!canOffer || offerBusy) return;
    setOfferBusy(true);
    setOfferError("");
    setOfferMessage("");
    try {
      const payload = await clinicianOfferScreening({
        instrumentId: tapsOption.instrument_id,
        offerKind,
        clinicianReviewId,
        patientId,
        guestSessionId,
      });
      setOfferMessage(
        offerKind === "reoffer"
          ? "Optional TAPS screening re-offered to the patient."
          : "Optional TAPS screening offered to the patient.",
      );
      onOfferComplete?.(payload);
    } catch (err) {
      setOfferError(err.message || "Could not record screening offer.");
    } finally {
      setOfferBusy(false);
    }
  }

  return (
    <section className="clinician-substance-screening" aria-label="Substance use screening">
      <button
        type="button"
        className="uspstf-collapsible-toggle clinician-substance-screening-toggle"
        aria-expanded={expanded}
        aria-controls="clinician-substance-screening-panel"
        onClick={() => setExpanded((current) => !current)}
      >
        {panelTitle} {expanded ? "▾" : "▸"}
      </button>
      {expanded ? (
        <div
          id="clinician-substance-screening-panel"
          className="clinician-substance-screening-panel"
        >
          <div className="clinician-screening-offer-actions">
            <p className="muted">
              Patient path: optional NIDA TAPS. Clinician path: ASSIST-style interviewer aid
              with Low / Moderate / High feedback. Neither is a diagnosis.
            </p>
            <div className="clinician-screening-offer-buttons">
              <button
                type="button"
                className="secondary-button"
                disabled={!canOffer || offerBusy}
                aria-label={offerLabel}
                onClick={handleOffer}
              >
                {offerBusy ? "Recording…" : offerLabel}
              </button>
              <button
                type="button"
                className="primary-button"
                aria-label="Conduct ASSIST-style interview"
                onClick={() => setAssistInterviewOpen(true)}
              >
                Conduct ASSIST-style interview
              </button>
            </div>
            {offerMessage ? <p className="muted" role="status" aria-live="polite">{offerMessage}</p> : null}
            {offerError ? <p className="error-text" role="alert">{offerError}</p> : null}
          </div>

          {assistFeedback ? (
            <div className="clinician-assist-feedback" aria-label="ASSIST-style interview results">
              <p>
                <strong>Latest ASSIST-style interview</strong>
                {" "}
                <span className="muted">(this visit · interviewer aid)</span>
              </p>
              <AssistStyleFeedbackReport report={assistFeedback} />
            </div>
          ) : null}

          {screeningResults.map((entry) => {
            const disclaimer =
              entry.disclaimer
              || optionPresentation.disclaimer
              || "Screening results are not a diagnosis and require clinical interpretation.";
            const attribution =
              entry.attribution_label
              || optionPresentation.attribution_label
              || "Source: National Institute on Drug Abuse (NIDA) TAPS Tool";
            const diagnosis = entry.diagnosis || entry.clinical_diagnosis || "Not assessed by TAPS";
            if (entry.status === "declined") {
              return (
                <article key={entry.session_id || entry.instrument_id} className="clinician-screening-result">
                  <p><strong>Status:</strong> declined</p>
                  <p>{entry.clinician_status_label || "Screening declined — no result."}</p>
                  <p><strong>Diagnosis:</strong> {diagnosis}</p>
                  <p className="muted">{disclaimer}</p>
                  <p className="muted">{attribution}</p>
                  <p className="muted">No adverse clinical flag. Medication safety findings unchanged.</p>
                </article>
              );
            }
            return (
              <article key={entry.session_id || entry.instrument_id} className="clinician-screening-result">
                <p><strong>Status:</strong> {entry.status || "completed"}</p>
                <p><strong>Completion date:</strong> {entry.completed_at || "—"}</p>
                <p><strong>Instrument version:</strong> {entry.instrument_version || "—"}</p>
                <p><strong>Source-defined substance-specific results:</strong></p>
                <DimensionResultList results={entry.dimension_results} />
                {!entry.dimension_results?.length ? (
                  <p>{entry.source_defined_results?.join?.(", ") || entry.interpretation?.label || "—"}</p>
                ) : null}
                <FurtherAssessmentList actions={entry.further_assessment_actions} />
                {(() => {
                  const nidaCards = buildTapsNidaResultCards(entry, "clinician");
                  if (!nidaCards.length) return null;
                  return (
                    <div
                      className="taps-nida-result-list clinician-taps-nida-results"
                      aria-label="NIDA TAPS clinician risk guidance"
                    >
                      <p>
                        <strong>NIDA TAPS clinician guidance</strong>
                        {" "}
                        <span className="muted">(from official TAPS Tool summary)</span>
                      </p>
                      {nidaCards.map((card) => (
                        <NidaResultCard key={card.id} card={card} />
                      ))}
                    </div>
                  );
                })()}
                <p><strong>Diagnosis:</strong> {diagnosis}</p>
                <p className="muted">{disclaimer}</p>
                <p className="muted">{attribution}</p>
                <button
                  type="button"
                  className="secondary-button"
                  aria-expanded={showTechnical}
                  onClick={() => setShowTechnical((current) => !current)}
                >
                  {showTechnical ? "Hide technical details" : "Show technical details"}
                </button>
                {showTechnical ? (
                  <>
                    <details open>
                      <summary>Responses</summary>
                      <pre>{JSON.stringify(entry.responses || {}, null, 2)}</pre>
                    </details>
                    <details>
                      <summary>Branching history</summary>
                      <pre>{JSON.stringify(entry.branching_history || [], null, 2)}</pre>
                    </details>
                    <details>
                      <summary>Score details</summary>
                      <pre>{JSON.stringify(entry.score_details || {}, null, 2)}</pre>
                    </details>
                    <details>
                      <summary>Interpretation</summary>
                      <pre>{JSON.stringify(entry.interpretation || {}, null, 2)}</pre>
                    </details>
                  </>
                ) : null}
              </article>
            );
          })}
          {!screeningResults.length ? (
            <p className="muted">No completed patient TAPS sessions for this review yet.</p>
          ) : null}
        </div>
      ) : null}

      <AssistStyleClinicianInterviewModal
        open={assistInterviewOpen}
        onClose={() => setAssistInterviewOpen(false)}
        onCompleted={(report) => setAssistFeedback(report)}
      />
    </section>
  );
}
