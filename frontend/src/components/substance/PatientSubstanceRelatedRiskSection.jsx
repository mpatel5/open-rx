import { useState } from "react";
import PreventiveCollapsibleSection from "./PreventiveCollapsibleSection.jsx";

export function substanceRelatedRiskReportFromAnalysis(report) {
  return report?.result?.substance_related_risk_report || report?.substance_related_risk_report || null;
}

export function buildPatientSubstanceRelatedRiskPresentation(section) {
  if (!section?.items?.length && !section?.screening_options?.length) {
    return { showSection: false };
  }
  return {
    showSection: true,
    header: section.section_title || "Medicine and substance safety",
    collapsedPreview: section.items?.[0]?.what_openrx_detected || null,
    items: section.items || [],
    screeningOptions: (section.screening_options || []).filter((option) => option.patient_title),
  };
}

export default function PatientSubstanceRelatedRiskSection({ section }) {
  const [expanded, setExpanded] = useState(
    () => Boolean(section?.collapsible_default_expanded),
  );
  const presentation = buildPatientSubstanceRelatedRiskPresentation(section);
  if (!presentation.showSection) return null;

  return (
    <PreventiveCollapsibleSection
      className="patient-section patient-substance-risk"
      headingClassName="patient-substance-risk-heading"
      toggleClassName="patient-substance-risk-toggle uspstf-collapsible-toggle"
      panelClassName="patient-substance-risk-panel uspstf-collapsible-panel"
      title={presentation.header}
      preview={!expanded ? presentation.collapsedPreview : null}
      expanded={expanded}
      onToggle={() => setExpanded((current) => !current)}
      HeadingTag="h3"
    >
      <div className="patient-substance-risk-list">
        {presentation.items.map((item, index) => (
          <article key={item.finding_kind + String(index)} className="patient-substance-risk-card">
            {item.what_openrx_detected ? (
              <h4 className="patient-substance-risk-title">{item.what_openrx_detected}</h4>
            ) : null}
            {item.why_it_may_matter ? <p>{item.why_it_may_matter}</p> : null}
            {item.source_supported_next_step ? (
              <p className="muted">{item.source_supported_next_step}</p>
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
      {presentation.screeningOptions.length > 0 ? (
        <footer className="patient-substance-risk-footer muted">
          {presentation.screeningOptions.map((option) => (
            <p key={option.instrument_id}>{option.patient_title}</p>
          ))}
        </footer>
      ) : null}
    </PreventiveCollapsibleSection>
  );
}
