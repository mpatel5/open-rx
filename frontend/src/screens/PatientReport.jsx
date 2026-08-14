import AssistantBox from "../components/AssistantBox";
import PatientPreventiveSection from "../components/preventive/PatientPreventiveSection.jsx";
import PatientSubstanceRelatedRiskSection from "../components/substance/PatientSubstanceRelatedRiskSection.jsx";
import PatientOpioidSafetyTrajectorySection from "../components/substance/PatientOpioidSafetyTrajectorySection.jsx";
import { patientSubstanceSectionFromAnalysis, ensureGuestScreeningContextId } from "../lib/substanceScreening.js";
import { evidenceLinksForAction, evidenceProvenanceLabel } from "../lib/evidenceLinks";
import { COST_PLUS_DRUGS_URL, cheaperAlternativesForDisplay, costPriceSource, formatMonthlyCost } from "../lib/patientAskCards";
import {
  buildUspstfPreventiveCareModel,
  preventiveCareReportFromAnalysis,
} from "../lib/uspstfPreventiveCare.js";

function PatientReport({ report, onNewReview, clinicianReviewId = null, guestSessionId = null }) {
  const summary = report.summary;
  const patientReport = report.result?.patient_report || {};
  const actions = summary.actions || [];
  const dq = summary.data_quality || {};
  const resolvedGuestSessionId = guestSessionId || ensureGuestScreeningContextId();

  const priorities = patientReport.top_priorities_today || [];
  const keyMessages = patientReport.key_messages || [];
  const questions = patientReport.questions_for_your_doctor || [];
  const prices = patientReport.medication_prices || [];
  const preventiveCare = buildUspstfPreventiveCareModel(
    preventiveCareReportFromAnalysis(report),
  );
  const substanceRiskSection = patientSubstanceSectionFromAnalysis(report);

  return (
    <div className="patient-report">
      <div className="report-header">
        <div>
          <h2>Your medication check</h2>
          <p className="muted">
            {summary.medication_count} medicines reviewed
            {summary.patient?.name && ` for ${summary.patient.name}`}
          </p>
        </div>
        <button className="secondary-button" onClick={onNewReview}>
          Start over
        </button>
      </div>

      {patientReport.score_note && <p className="patient-score">{patientReport.score_note}</p>}

      {(dq.missing?.length > 0 || dq.conflicts?.length > 0) && (
        <div className="patient-callout">
          <h3>Some information was missing or unclear</h3>
          <p>
            A few things couldn't be fully checked, so your care team may ask for
            lab work or details before making changes.
          </p>
          {dq.conflicts?.length > 0 && (
            <ul>
              {dq.conflicts.map((conflict, index) => (
                <li key={index}>{conflict.issue}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {keyMessages.length > 0 && (
        <section className="patient-section">
          <h3>The most important things</h3>
          <ul className="patient-list">
            {keyMessages.map((message, index) => (
              <li key={index}>{message}</li>
            ))}
          </ul>
        </section>
      )}

      <PatientPreventiveSection model={preventiveCare} />

      <PatientSubstanceRelatedRiskSection
        section={substanceRiskSection}
        guestSessionId={resolvedGuestSessionId}
        clinicianReviewId={clinicianReviewId}
      />
      <PatientOpioidSafetyTrajectorySection
        trajectory={substanceRiskSection?.opioid_safety_trajectory}
      />

      {actions.length > 0 && (
        <section className="patient-section">
          <h3>What we found</h3>
          {actions.map((action) => {
            const evidenceLinks = evidenceLinksForAction(action);
            const provenanceFallback =
              evidenceLinks.length === 0 ? evidenceProvenanceLabel(action) : null;
            return (
              <div className="patient-finding" key={action.id}>
                <p className="patient-finding-med">{action.medication || action.action}</p>
                <p>{action.plain_language || action.reason}</p>
                {provenanceFallback && (
                  <p className="finding-provenance" aria-label="Evidence source">
                    {provenanceFallback}
                  </p>
                )}
                {evidenceLinks.length > 0 && (
                  <div className="finding-evidence" aria-label="Evidence sources">
                    <span className="finding-evidence-label">Source</span>
                    {evidenceLinks.map((link) => (
                      <a
                        key={link.url}
                        className="finding-evidence-link"
                        href={link.url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {link.label} ↗
                      </a>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          <p className="muted">
            Don't stop or change any medicine on your own — talk with your care
            team first.
          </p>
        </section>
      )}

      {priorities.length > 0 && (
        <section className="patient-section">
          <h3>What to do today</h3>
          <ul className="patient-list">
            {priorities.map((item, index) => (
              <li key={index}>{typeof item === "string" ? item : item.text || item.label}</li>
            ))}
          </ul>
        </section>
      )}

      {questions.length > 0 && (
        <section className="patient-section" id="questions-for-your-doctor">
          <h3>Questions to ask your doctor or pharmacist</h3>
          <ul className="patient-list">
            {questions.map((question, index) => (
              <li key={index}>{typeof question === "string" ? question : question.text}</li>
            ))}
          </ul>
        </section>
      )}

      {prices.length > 0 && (
        <section className="patient-section">
          <h3>What your medicines cost (cash price)</h3>
          <p className="muted patient-cost-basis">
            Cash estimate ·{" "}
            <a
              href={COST_PLUS_DRUGS_URL}
              className="finding-evidence-link"
              target="_blank"
              rel="noopener noreferrer"
            >
              {costPriceSource(report)}
            </a>
            {" "}· before shipping · not insurance copays
          </p>
          <table>
            <thead>
              <tr>
                <th>Medicine</th>
                <th>Est. monthly cost</th>
              </tr>
            </thead>
            <tbody>
              {prices.map((price, index) => (
                <tr key={index}>
                  <td>{price.medication}</td>
                  <td>
                    {price.has_price ? `$${price.estimated_monthly_cost?.toFixed(2)}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {(() => {
            const cheaper = cheaperAlternativesForDisplay(report);
            if (!cheaper?.suggestions?.length) return null;
            return (
              <div className="patient-cheaper-alternatives">
                <h4 className="patient-cheaper-alternatives-title">{cheaper.headline}</h4>
                <ul className="patient-list">
                  {cheaper.suggestions.map((item) => (
                    <li key={`${item.kind}-${item.alternative_name}`}>
                      <strong>{item.title || item.alternative_name}</strong>
                      {" — "}
                      {item.plain_language}
                      {item.alternative_monthly_cost != null && (
                        <>
                          {" "}
                          (about {formatMonthlyCost(item.alternative_monthly_cost)}/mo
                          {item.estimated_monthly_savings
                            ? `, ~${formatMonthlyCost(item.estimated_monthly_savings)} less`
                            : ""}
                          )
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })()}
          {patientReport.cost_note && <p className="muted">{patientReport.cost_note}</p>}
        </section>
      )}

      <AssistantBox report={report} audience="patient" />
    </div>
  );
}

export default PatientReport;
