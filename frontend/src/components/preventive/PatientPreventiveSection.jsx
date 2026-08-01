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
  const [cardsExpanded, setCardsExpanded] = useState(false);
  const presentation = buildPatientPreventivePresentation(model, { expanded: cardsExpanded });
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
      {presentation.visibilitySummary ? (
        <p className="patient-preventive-visibility muted">{presentation.visibilitySummary}</p>
      ) : null}

      <div className="patient-preventive-list">
        {presentation.visibleCards.map((card) => (
          <article key={card.id} className="patient-preventive-card">
            {card.titleHtml ? (
              <UspstfHtmlContent html={card.titleHtml} className="patient-preventive-title" />
            ) : null}
            {card.summaryHtml ? (
              <UspstfHtmlContent html={card.summaryHtml} className="patient-preventive-summary" />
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
                  {card.materialTitle
                    ? `Read: ${card.materialTitle} ↗`
                    : presentation.consumerLinkLabel}
                </a>
              </p>
            ) : null}
          </article>
        ))}
      </div>

      {presentation.hiddenCount > 0 && !cardsExpanded ? (
        <div className="patient-preventive-more">
          <button
            type="button"
            className="secondary-button"
            onClick={() => setCardsExpanded(true)}
          >
            {presentation.expandLabel}
          </button>
        </div>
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
