/**
 * Shared TAPS NIDA-style result card (patient or clinician copy).
 */
export default function NidaResultCard({ card }) {
  const labels = card.sectionLabels || {
    implications: "Implications",
    suggestedAction: "Suggested Action",
    additionalResources: "Additional Resources",
  };
  const implicationParagraphs = String(card.implications || "")
    .split(/\n\n+/)
    .map((part) => part.trim())
    .filter(Boolean);

  return (
    <article className="taps-nida-result-card" aria-label={card.riskLevelTitle}>
      <h4 className="taps-nida-result-card-title">{card.riskLevelTitle}</h4>

      <section className="taps-nida-result-block">
        <h5>{labels.implications}</h5>
        {implicationParagraphs.map((paragraph) => (
          <p key={paragraph.slice(0, 48)}>{paragraph}</p>
        ))}
      </section>

      <section className="taps-nida-result-block">
        <h5>{labels.suggestedAction}</h5>
        {card.suggestedActionIntro ? <p>{card.suggestedActionIntro}</p> : null}
        {card.suggestedActions?.length ? (
          <ul className="taps-nida-result-actions">
            {card.suggestedActions.map((action) => (
              <li key={action}>{action}</li>
            ))}
          </ul>
        ) : null}
      </section>

      {card.additionalResources?.length ? (
        <section className="taps-nida-result-block">
          <h5>{labels.additionalResources}</h5>
          <ul className="taps-nida-result-resources">
            {card.additionalResources.map((resource) => (
              <li key={`${resource.url}-${resource.label}`}>
                <a
                  href={resource.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {resource.label} ↗
                </a>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </article>
  );
}
