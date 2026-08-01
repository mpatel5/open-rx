import { useState } from "react";
import PreventiveCollapsibleSection from "./PreventiveCollapsibleSection.jsx";
import UspstfHtmlContent from "./UspstfHtmlContent.jsx";
import {
  buildPatientPreventivePresentation,
  patientPreventiveSectionDefaultExpanded,
} from "../../lib/uspstfPreventiveCare.js";

export function buildPatientPreventiveSectionPresentation(model) {
  return buildPatientPreventivePresentation(model);
}

export default function PatientPreventiveSection({ model }) {
  const [sectionExpanded, setSectionExpanded] = useState(
    () => patientPreventiveSectionDefaultExpanded(),
  );
  const presentation = buildPatientPreventivePresentation(model);
  if (!presentation.showSection) return null;

  return (
    <PreventiveCollapsibleSection
      className="patient-section patient-preventive"
      headingClassName="patient-preventive-heading"
      toggleClassName="patient-preventive-toggle uspstf-collapsible-toggle"
      panelClassName="patient-preventive-panel uspstf-collapsible-panel"
      title={presentation.header}
      preview={!sectionExpanded ? presentation.collapsedPreview : null}
      expanded={sectionExpanded}
      onToggle={() => setSectionExpanded((current) => !current)}
      HeadingTag="h3"
    >
      <p className="muted">{presentation.intro}</p>

      <div className="patient-preventive-list">
        {presentation.visibleCards.map((card) => (
          <article key={card.id} className="patient-preventive-card">
            {card.titleHtml ? (
              <UspstfHtmlContent html={card.titleHtml} className="patient-preventive-title" />
            ) : null}
            {card.textHtml ? (
              <UspstfHtmlContent html={card.textHtml} className="patient-preventive-text" />
            ) : null}
            {card.sourceUrl ? (
              <p className="patient-preventive-source">
                <a
                  href={card.sourceUrl}
                  className="finding-evidence-link"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  View on USPSTF ↗
                </a>
              </p>
            ) : null}
          </article>
        ))}
      </div>

      {presentation.hiddenCount > 0 ? (
        <p className="muted">
          {presentation.hiddenCount} additional preventive recommendation
          {presentation.hiddenCount === 1 ? "" : "s"} may apply. Discuss the full list with your healthcare professional.
        </p>
      ) : null}

      <footer className="patient-preventive-footer muted">
        <p>{presentation.sourceLabel}</p>
        {presentation.citation ? <p>{presentation.citation}</p> : null}
        {presentation.copyrightUrl ? (
          <p>
            <a
              href={presentation.copyrightUrl}
              className="finding-evidence-link"
              target="_blank"
              rel="noopener noreferrer"
            >
              USPSTF copyright notice ↗
            </a>
          </p>
        ) : null}
      </footer>
    </PreventiveCollapsibleSection>
  );
}
