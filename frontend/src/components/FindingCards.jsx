import { evidenceLinksForAction, evidenceProvenanceLabel, medlineplusConsistencyNote } from "../lib/evidenceLinks";
import {
  COST_PLUS_DRUGS_URL,
  costPriceSource,
  formatMonthlyCost,
  medicationPricesForDisplay,
} from "../lib/patientAskCards";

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
  const prices = medicationPricesForDisplay(analysis);
  const monthlyTotal = summary?.cost?.estimated_monthly_regimen_cost;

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
            // Only show a plain source string when there are no clickable links —
            // never duplicate DailyMed/MedlinePlus above the Evidence block.
            const provenanceFallback =
              evidenceLinks.length === 0 ? evidenceProvenanceLabel(action) : null;
            const mpNote = medlineplusConsistencyNote(action);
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
                {mpNote && (
                  <p className="muted finding-medlineplus-note">{mpNote}</p>
                )}
              </article>
            );
          })}
        </div>
      )}

      {prices.length > 0 && (
        <section className="patient-cost-section" aria-label="Medication costs">
          <p className="patient-ask-cards-title">Medication costs</p>
          <p className="muted patient-cost-basis">
            Cash estimate ·{" "}
            <a
              href={COST_PLUS_DRUGS_URL}
              className="finding-evidence-link"
              target="_blank"
              rel="noopener noreferrer"
            >
              {costPriceSource(analysis)}
            </a>
            {" "}· before shipping · not insurance copays
            {monthlyTotal != null
              ? ` · regimen total ${formatMonthlyCost(monthlyTotal)}/month`
              : ""}
          </p>
          <ul className="patient-cost-list">
            {prices.map((price) => {
              const amount = formatMonthlyCost(price.estimated_monthly_cost);
              return (
                <li key={price.medication} className="patient-cost-row">
                  <span className="patient-cost-med">{price.medication}</span>
                  <span className={`patient-cost-amount${price.has_price ? "" : " patient-cost-amount--unavailable"}`}>
                    {price.has_price && amount ? `${amount}/mo` : "No catalog match"}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

export default FindingCards;
