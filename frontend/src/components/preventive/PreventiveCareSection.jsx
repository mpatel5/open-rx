import { useState } from "react";
import UspstfHtmlContent from "./UspstfHtmlContent.jsx";
import {
  buildClinicianPreventivePresentation,
  buildUspstfAskPrompt,
} from "../../lib/uspstfPreventiveCare.js";

export function buildPreventiveCareSectionPresentation(model, options = {}) {
  return buildClinicianPreventivePresentation(model, options);
}

export default function PreventiveCareSection({ model, onAskOpenRx = null }) {
  const [expanded, setExpanded] = useState(false);
  const presentation = buildClinicianPreventivePresentation(model, { expanded });

  if (!presentation.showSection) return null;

  return (
    <section className="cmc-preventive" aria-labelledby="cmc-preventive-title">
      <div className="cmc-preventive-header">
        <h2 id="cmc-preventive-title" className="cmc-section-title">
          {presentation.header}
        </h2>
        {model?.status === "ready" && model.totalCount > 0 ? (
          <p className="cmc-preventive-count muted">
            {model.totalCount} grade A/B recommendation{model.totalCount === 1 ? "" : "s"}
          </p>
        ) : null}
      </div>

      {presentation.showOperationalMessage ? (
        <p className="cmc-preventive-operational muted">{presentation.operationalMessage}</p>
      ) : null}

      {presentation.showCards ? (
        <div className="cmc-preventive-list">
          {presentation.visibleCards.map((card) => (
            <article key={card.id} className="cmc-preventive-card">
              <div className="cmc-preventive-card-header">
                {card.grade ? (
                  <span className="cmc-preventive-grade">Grade {card.grade}</span>
                ) : null}
                {card.topic ? (
                  <span className="cmc-preventive-topic">{card.topic}</span>
                ) : null}
              </div>
              {card.titleHtml ? (
                <UspstfHtmlContent html={card.titleHtml} className="cmc-preventive-title" />
              ) : null}
              {card.textHtml ? (
                <UspstfHtmlContent html={card.textHtml} className="cmc-preventive-text" />
              ) : null}
              {card.sourceUrl ? (
                <p className="cmc-preventive-source">
                  <a href={card.sourceUrl} target="_blank" rel="noreferrer">
                    View on USPSTF ↗
                  </a>
                </p>
              ) : null}
              {onAskOpenRx ? (
                <button
                  type="button"
                  className="secondary-button cmc-preventive-ask"
                  onClick={() => onAskOpenRx({
                    id: `uspstf-${card.id}`,
                    label: card.topic || "USPSTF preventive recommendation",
                    prompt: buildUspstfAskPrompt(card),
                  })}
                >
                  Ask OpenRx
                </button>
              ) : null}
            </article>
          ))}
        </div>
      ) : null}

      {presentation.hiddenCount > 0 && !expanded ? (
        <div className="cmc-preventive-more">
          <button
            type="button"
            className="secondary-button"
            onClick={() => setExpanded(true)}
          >
            {presentation.expandLabel}
          </button>
          <a href={presentation.indexUrl} target="_blank" rel="noreferrer">
            Browse all USPSTF recommendations ↗
          </a>
        </div>
      ) : null}

      {model?.status === "ready" && model.totalCount > 0 ? (
        <footer className="cmc-preventive-footer muted">
          <p>{model.citation}</p>
          {model.copyrightUrl ? (
            <p>
              <a href={model.copyrightUrl} target="_blank" rel="noreferrer">
                USPSTF copyright notice ↗
              </a>
            </p>
          ) : null}
        </footer>
      ) : null}
    </section>
  );
}
