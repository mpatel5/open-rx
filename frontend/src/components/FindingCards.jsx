import { evidenceLinksForAction } from "../lib/evidenceLinks";

const PRIORITY_RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };

function sortActions(actions) {
  return [...(actions || [])].sort(
    (a, b) => (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
  );
}

function FindingCards({ analysis, onOpenFull, onDraftNote }) {
  const summary = analysis?.summary;
  const actions = sortActions(summary?.actions).slice(0, 8);
  const risk = summary?.risk;
  const dq = summary?.data_quality;

  return (
    <div className="inline-findings">
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">Engine-verified</p>
          <h3>
            {summary?.patient?.name || "Patient"}
            {summary?.patient?.age != null ? `, ${summary.patient.age}` : ""}
          </h3>
          <p className="muted">
            {summary?.medication_count ?? 0} medications
            {risk?.display ? ` · Risk: ${risk.display}` : ""}
            {dq?.completeness_pct != null ? ` · Data ${dq.completeness_pct}%` : ""}
          </p>
        </div>
        <div className="note-buttons">
          {onOpenFull && (
            <button className="secondary-button" onClick={() => onOpenFull(analysis)}>
              Full analysis →
            </button>
          )}
          {onDraftNote && (
            <button className="primary-button" onClick={() => onDraftNote(analysis)}>
              Draft clinical note
            </button>
          )}
        </div>
      </div>

      {actions.length === 0 ? (
        <p className="muted">No actionable findings — regimen looks appropriate.</p>
      ) : (
        <div className="inline-finding-list">
          {actions.map((action) => {
            const evidenceLinks = evidenceLinksForAction(action);
            return (
              <article
                key={action.id}
                className={`inline-finding inline-finding--${(action.priority || "medium").toLowerCase()}`}
              >
                <div className="finding-badges">
                  <span className={`badge badge--${(action.priority || "").toLowerCase()}`}>
                    {action.priority}
                  </span>
                  {action.urgency && <span className="badge badge--plain">{action.urgency}</span>}
                </div>
                <p className="inline-finding-title">{action.action}</p>
                <p className="inline-finding-reason">{action.reason}</p>
                {action.plain_language && (
                  <p className="inline-finding-plain">{action.plain_language}</p>
                )}
                {evidenceLinks.length > 0 && (
                  <div className="finding-evidence" aria-label="Evidence sources">
                    <span className="finding-evidence-label">Evidence</span>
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
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default FindingCards;
