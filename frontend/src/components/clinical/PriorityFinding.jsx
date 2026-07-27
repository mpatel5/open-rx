import { useId } from "react";

const SEVERITY_LABEL = {
  high: "High",
  medium: "Medium",
  low: "Low",
};

export default function PriorityFinding({
  finding,
  expanded,
  disposition,
  onToggle,
  onAccept,
  onModify,
  onDismiss,
  onViewEvidence,
  onViewSupportingGuidelines,
  onAskOpenRx,
}) {
  const panelId = useId();
  const statusLabel = disposition || finding.status;

  return (
    <article className={`cmc-finding cmc-finding--${finding.severity}`}>
      <h3 className="cmc-finding-heading">
        <button
          type="button"
          className="cmc-finding-toggle"
          aria-expanded={expanded}
          aria-controls={panelId}
          onClick={onToggle}
        >
          <span className="cmc-finding-rank" aria-hidden="true">{finding.rank}</span>
          <span className="cmc-finding-summary">
            <span className="cmc-finding-title-row">
              <span className={`cmc-severity-badge cmc-severity-badge--${finding.severity}`}>
                {SEVERITY_LABEL[finding.severity] || "Low"}
              </span>
              <span className="cmc-finding-title">{finding.title}</span>
              {statusLabel && statusLabel !== "open" && (
                <span className="cmc-finding-status">{statusLabel}</span>
              )}
            </span>
            <span className="cmc-finding-subtitle">{finding.subtitle}</span>
            {finding.sourceAgreement === "conflicting" && finding.conflictNote ? (
              <span className="cmc-finding-conflict muted">{finding.conflictNote}</span>
            ) : null}
          </span>
        </button>
      </h3>

      <div
        id={panelId}
        className="cmc-finding-panel"
        hidden={!expanded}
        role="region"
        aria-label={`Details for finding ${finding.rank}`}
      >
        <div className="cmc-finding-detail-grid">
          <div>
            <h4>Reason</h4>
            <p>{finding.reason}</p>
          </div>
          <div>
            <h4>Recommendation</h4>
            <p>{finding.recommendation}</p>
          </div>
        </div>

        <div className="cmc-finding-evidence">
          <h4>Evidence</h4>
          {finding.evidence?.length ? (
            <ul className="cmc-evidence-list">
              {finding.evidence.map((item) => (
                <li key={`${item.label}-${item.url || item.excerpt || "chart"}`}>
                  <div className="cmc-evidence-item">
                    {item.url ? (
                      <a href={item.url} target="_blank" rel="noreferrer">
                        {item.label}
                      </a>
                    ) : (
                      <span>{item.chart ? `${item.label} (patient chart)` : item.label}</span>
                    )}
                    {item.section ? <span className="cmc-evidence-section"> · {item.section}</span> : null}
                    {item.relationship === "supporting" ? (
                      <span className="cmc-evidence-relationship"> · Supporting</span>
                    ) : null}
                  </div>
                  {item.excerpt ? (
                    <p className="cmc-evidence-excerpt muted">{item.excerpt}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No linked sources — see patient chart rail.</p>
          )}
        </div>

        {finding.supportingGuidelines?.length > 0 && (
          <div className="cmc-finding-supporting-guidelines">
            <button
              type="button"
              className="cmc-supporting-guidelines-trigger"
              onClick={onViewSupportingGuidelines}
            >
              View supporting guideline details
            </button>
          </div>
        )}

        <div className="cmc-finding-actions">
          <button type="button" className="primary-button" onClick={onAccept}>
            Accept recommendation
          </button>
          <button type="button" className="secondary-button" onClick={onModify}>
            Modify
          </button>
          <button type="button" className="secondary-button" onClick={onDismiss}>
            Dismiss
          </button>
          <button type="button" className="secondary-button" onClick={onViewEvidence}>
            View evidence
          </button>
          <button type="button" className="secondary-button" onClick={onAskOpenRx}>
            Ask OpenRx
          </button>
        </div>
      </div>
    </article>
  );
}
