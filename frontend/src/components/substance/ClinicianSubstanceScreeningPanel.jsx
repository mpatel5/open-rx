import { useState } from "react";
import { clinicianOfferScreening } from "../../api";
import { buildTapsClinicianReport } from "../../lib/tapsClinicianReport.js";
import PreventiveCollapsibleSection from "../preventive/PreventiveCollapsibleSection.jsx";
import TapsClinicianReport from "./TapsClinicianReport.jsx";

/** Section title — parallel to USPSTF “Preventive care”. */
export const TAPS_CLINICIAN_SECTION_TITLE = "Medicine & substance safety";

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

function collapsedSummary({ screeningResults, canOffer }) {
  const completed = screeningResults.filter((entry) => entry.status && entry.status !== "declined");
  const declined = screeningResults.some((entry) => entry.status === "declined");
  if (completed.length) {
    return `NIDA TAPS · ${completed.length} report${completed.length === 1 ? "" : "s"} ready`;
  }
  if (declined) return "NIDA TAPS · Declined — can re-offer";
  if (canOffer) return "NIDA TAPS · Offer optional screening";
  return "NIDA TAPS · Optional patient screening";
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
  const screeningResults = report?.screening_results || [];
  const screeningOptions = report?.screening_options || [];
  const tapsOption =
    screeningOptions.find((option) => option.instrument_id === "inst_nida_taps_v1")
    || screeningOptions[0]
    || null;

  const optionPresentation = tapsOption?.clinician_presentation || {};
  const hasDecline = screeningResults.some((entry) => entry.status === "declined");
  const offerKind = hasDecline ? "reoffer" : "initial_offer";
  const offerLabel = hasDecline ? "Re-offer TAPS" : "Offer TAPS";
  const canOffer = Boolean(
    tapsOption?.instrument_id
    && (clinicianReviewId || patientId || guestSessionId),
  );
  const summary = !expanded
    ? collapsedSummary({ screeningResults, canOffer })
    : null;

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
    <PreventiveCollapsibleSection
      className="cmc-taps-screening clinician-substance-screening"
      headingClassName="cmc-taps-screening-heading"
      toggleClassName="cmc-taps-screening-toggle uspstf-collapsible-toggle"
      panelClassName="cmc-taps-screening-panel uspstf-collapsible-panel"
      title={TAPS_CLINICIAN_SECTION_TITLE}
      summary={summary}
      expanded={expanded}
      onToggle={() => setExpanded((current) => !current)}
      HeadingTag="h2"
    >
      <div className="clinician-screening-offer-actions no-print">
        <p className="muted">
          Offer optional NIDA TAPS to the patient. When they complete it, a clinician TAPS
          report (official NIDA taps-summary guidance) appears here. This is not a diagnosis.
        </p>
        <div className="clinician-screening-offer-buttons">
          <button
            type="button"
            className="primary-button"
            disabled={!canOffer || offerBusy}
            aria-label={offerLabel}
            onClick={handleOffer}
          >
            {offerBusy ? "Recording…" : offerLabel}
          </button>
        </div>
        {offerMessage ? <p className="muted" role="status" aria-live="polite">{offerMessage}</p> : null}
        {offerError ? <p className="error-text" role="alert">{offerError}</p> : null}
      </div>

      {screeningResults.map((entry) => {
        if (entry.status === "declined") {
          return (
            <article key={entry.session_id || entry.instrument_id} className="clinician-screening-result">
              <p><strong>Status:</strong> declined</p>
              <p>{entry.clinician_status_label || "Screening declined — no result."}</p>
              <p className="muted">
                {entry.disclaimer
                  || optionPresentation.disclaimer
                  || "Screening results are not a diagnosis and require clinical interpretation."}
              </p>
            </article>
          );
        }

        const tapsReport = buildTapsClinicianReport(entry);
        return (
          <article
            key={entry.session_id || entry.instrument_id}
            className="clinician-screening-result clinician-taps-report-wrap"
          >
            <TapsClinicianReport report={tapsReport} />
            <FurtherAssessmentList actions={entry.further_assessment_actions} />
            <button
              type="button"
              className="secondary-button no-print"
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
    </PreventiveCollapsibleSection>
  );
}
