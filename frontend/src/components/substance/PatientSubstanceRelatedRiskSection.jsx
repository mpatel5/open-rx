import { useState } from "react";
import PreventiveCollapsibleSection from "../preventive/PreventiveCollapsibleSection.jsx";
import ScreeningSessionFlow from "./ScreeningSessionFlow.jsx";
import {
  buildPatientSubstanceRelatedRiskPresentation,
  completedScreeningPresentation,
  patientEducationPresentation,
  screeningPresentationFromOption,
  shouldShowStartScreening,
  substanceRelatedRiskReportFromAnalysis,
  usesFullScreenStepper,
} from "../../lib/substanceScreening";

export {
  buildPatientSubstanceRelatedRiskPresentation,
  substanceRelatedRiskReportFromAnalysis,
};

export default function PatientSubstanceRelatedRiskSection({
  section,
  guestSessionId,
}) {
  const [expanded, setExpanded] = useState(
    () => Boolean(section?.collapsible_default_expanded),
  );
  const [activeScreening, setActiveScreening] = useState(null);
  const [declinedToolIds, setDeclinedToolIds] = useState(() => new Set());
  const [expandedResultKeys, setExpandedResultKeys] = useState(() => new Set());
  const [completedResults, setCompletedResults] = useState(
    () => section?.screening_results || [],
  );
  const presentation = buildPatientSubstanceRelatedRiskPresentation({
    ...section,
    screening_results: completedResults,
  });
  const education = patientEducationPresentation({
    ...section,
    patient_education_resources: presentation.patientEducationResources,
    patient_education: presentation.patientEducation,
  });
  if (!presentation.showSection) return null;

  const screeningTools = presentation.additionalTools.filter(
    (tool) => tool.tool_kind === "screening_instrument" || tool.instrument_id,
  );

  return (
    <>
      <PreventiveCollapsibleSection
        className="patient-section patient-substance-risk"
        headingClassName="patient-substance-risk-heading"
        toggleClassName="patient-substance-risk-toggle uspstf-collapsible-toggle"
        panelClassName="patient-substance-risk-panel uspstf-collapsible-panel"
        title={presentation.header}
        preview={!expanded ? presentation.items?.[0]?.what_openrx_detected : null}
        expanded={expanded}
        onToggle={() => setExpanded((current) => !current)}
        HeadingTag="h3"
      >
        <div className="patient-substance-risk-list">
          {presentation.items.map((item, index) => (
            <article key={(item.finding_kind || "finding") + String(index)} className="patient-substance-risk-card">
              {item.what_openrx_detected ? (
                <>
                  <h4 className="patient-substance-risk-label">What OpenRx detected</h4>
                  <p className="patient-substance-risk-title">{item.what_openrx_detected}</p>
                </>
              ) : null}
              {item.why_it_may_matter ? (
                <>
                  <h4 className="patient-substance-risk-label">Why it may matter</h4>
                  <p>{item.why_it_may_matter}</p>
                </>
              ) : null}
              {item.source_supported_next_step ? (
                <>
                  <h4 className="patient-substance-risk-label">Recommended next step</h4>
                  <p className="muted">{item.source_supported_next_step}</p>
                </>
              ) : null}
              {item.evidence?.length ? (
                <>
                  <h4 className="patient-substance-risk-label">Evidence</h4>
                  <ul className="patient-list">
                    {item.evidence.map((entry, evidenceIndex) => (
                      <li key={evidenceIndex}>{entry.source_title || entry.source || "Source evidence"}</li>
                    ))}
                  </ul>
                </>
              ) : null}
              {item.optional_screening_available ? (
                <p className="muted">Optional screening may be available.</p>
              ) : null}
              {item.clinician_review_required ? (
                <p className="muted">Your clinician should review this.</p>
              ) : null}
            </article>
          ))}
        </div>

        {screeningTools.length || presentation.screeningResults.length ? (
          <section className="patient-substance-risk-tools">
            <h4 className="patient-substance-risk-label">Additional tools</h4>
            <ul className="patient-list">
              <li>Substance-use screening</li>
              <li className="muted">Other future governed tools</li>
            </ul>
            {screeningTools.map((tool) => {
              const toolKey = tool.tool_id || tool.instrument_id;
              if (declinedToolIds.has(toolKey)) return null;
              const card = screeningPresentationFromOption(tool);
              if (!shouldShowStartScreening(tool)) {
                return (
                  <p key={toolKey} className="muted">
                    {tool.title || tool.patient_title || "Optional substance-use screening"}
                  </p>
                );
              }
              return (
                <article key={toolKey} className="patient-screening-tool-card">
                  <h5>{card.title}</h5>
                  {card.description ? <p>{card.description}</p> : null}
                  {card.disclaimer ? <p className="muted">{card.disclaimer}</p> : null}
                  <div className="patient-screening-tool-actions">
                    <button
                      type="button"
                      className="primary-button"
                      onClick={() => setActiveScreening(card)}
                    >
                      {card.startLabel}
                    </button>
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => setDeclinedToolIds((current) => new Set(current).add(toolKey))}
                    >
                      {card.declineLabel}
                    </button>
                  </div>
                </article>
              );
            })}
          </section>
        ) : null}

        {presentation.screeningResults.map((result, index) => {
          const card = completedScreeningPresentation(result);
          if (!card) return null;
          const resultKey = `${card.instrument || "screening"}-${index}`;
          const detailsExpanded = expandedResultKeys.has(resultKey);
          return (
            <article key={resultKey} className="patient-screening-result-card">
              <h4>{card.title}</h4>
              <p className="muted">Instrument: {card.instrument}</p>
              {card.completedAt ? <p className="muted">Completed: {card.completedAt}</p> : null}
              {card.sourceDefinedResult ? <p>{card.sourceDefinedResult}</p> : null}
              {card.recommendedNextStep ? <p>{card.recommendedNextStep}</p> : null}
              <p className="muted">{card.disclaimer}</p>
              {detailsExpanded && card.interpretation?.description ? (
                <p className="patient-screening-result-details">{card.interpretation.description}</p>
              ) : null}
              {card.showNumericScore && card.score != null ? (
                <p className="muted">Score: {String(card.score)}</p>
              ) : null}
              <div className="patient-screening-tool-actions">
                {card.viewDetailsLabel ? (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => {
                      setExpandedResultKeys((current) => {
                        const next = new Set(current);
                        if (next.has(resultKey)) next.delete(resultKey);
                        else next.add(resultKey);
                        return next;
                      });
                    }}
                  >
                    {card.viewDetailsLabel}
                  </button>
                ) : null}
                {card.discussWithClinicianLabel ? (
                  <a className="secondary-button" href="#questions-for-your-doctor">
                    {card.discussWithClinicianLabel}
                  </a>
                ) : null}
              </div>
            </article>
          );
        })}

        {education.showSection ? (
          <section className="patient-substance-education">
            <h4 className="patient-substance-risk-label">{education.sectionLabel}</h4>
            {education.resources.map((resource) => (
              <article key={resource.resourceId} className="patient-education-resource-card">
                <h5 className="patient-education-resource-title">{resource.title}</h5>
                {resource.learnTopics.length ? (
                  <>
                    <p className="patient-education-resource-label">Learn:</p>
                    <ul className="patient-list patient-education-resource-topics">
                      {resource.learnTopics.map((topic) => (
                        <li key={topic}>{topic}</li>
                      ))}
                    </ul>
                  </>
                ) : null}
                <p className="muted patient-education-resource-source">
                  Source: {resource.publisherAttribution}
                </p>
                {resource.topicUrl ? (
                  <a
                    className="secondary-button patient-education-resource-link"
                    href={resource.topicUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {resource.readLabel}
                  </a>
                ) : null}
              </article>
            ))}
          </section>
        ) : null}
      </PreventiveCollapsibleSection>

      {activeScreening ? (
        <div className="screening-flow-overlay">
          <ScreeningSessionFlow
            instrumentId={activeScreening.instrumentId}
            guestSessionId={guestSessionId}
            presentation={activeScreening}
            mode={usesFullScreenStepper() ? "fullscreen" : "modal"}
            onClose={() => setActiveScreening(null)}
            onCompleted={(payload) => {
              if (payload?.screening_result) {
                setCompletedResults((current) => [...current, payload.screening_result]);
              }
              setActiveScreening(null);
            }}
          />
        </div>
      ) : null}
    </>
  );
}
