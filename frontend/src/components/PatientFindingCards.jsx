import { evidenceLinksForAction } from "../lib/evidenceLinks";
import {
  buildAskCards,
  formatMonthlyCost,
  medicationPricesForDisplay,
} from "../lib/patientAskCards";

const PRIORITY_RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };

function sortActions(actions) {
  return [...(actions || [])].sort(
    (a, b) => (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
  );
}

function patientLine(action) {
  return (
    action.plain_language
    || action.reason
    || action.action
    || "Something about this medicine may need a closer look."
  );
}

function asTextList(items) {
  return (items || [])
    .map((item) => {
      if (typeof item === "string") return item.trim();
      if (item && typeof item === "object") {
        return String(item.text || item.label || item.question || "").trim();
      }
      return "";
    })
    .filter(Boolean);
}

function discussionLinks(actions) {
  const links = [];
  const seen = new Set();
  for (const action of actions || []) {
    for (const link of evidenceLinksForAction(action)) {
      const key = link.url.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      links.push(link);
    }
  }
  return links.slice(0, 4);
}

function EvidenceLinks({ links, label = "Source" }) {
  if (!links.length) return null;
  return (
    <div className="finding-evidence" aria-label="Evidence sources">
      <span className="finding-evidence-label">{label}</span>
      {links.map((link) => (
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
  );
}

function MedicationCostSection({ analysis }) {
  const prices = medicationPricesForDisplay(analysis);
  if (!prices.length) return null;

  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const costNote =
    summary?.cost?.cost_note
    || summary?.patient_messages?.cost_note
    || patientReport.cost_note;
  const monthlyTotal = summary?.cost?.estimated_monthly_regimen_cost;
  const pricedCount = prices.filter((item) => item.has_price).length;

  return (
    <section className="patient-cost-section" aria-label="Medication costs">
      <p className="patient-ask-cards-title">What your medicines cost</p>
      <p className="muted patient-cost-basis">
        Estimated cash/generic prices (not insurance copays)
        {monthlyTotal != null && pricedCount > 0
          ? ` · about ${formatMonthlyCost(monthlyTotal)}/month total`
          : ""}
      </p>
      <ul className="patient-cost-list">
        {prices.map((price) => {
          const amount = formatMonthlyCost(price.estimated_monthly_cost);
          return (
            <li key={price.medication} className="patient-cost-row">
              <span className="patient-cost-med">{price.medication}</span>
              <span className={`patient-cost-amount${price.has_price ? "" : " patient-cost-amount--unavailable"}`}>
                {price.has_price && amount ? `${amount}/mo` : "Cost unavailable"}
              </span>
            </li>
          );
        })}
      </ul>
      {costNote && <p className="muted patient-cost-note">{costNote}</p>}
    </section>
  );
}

function PatientFindingCards({ analysis, onAskQuestion, asking }) {
  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const patientMessages = summary?.patient_messages || {};
  const actions = sortActions(summary?.actions).slice(0, 6);
  const keyMessages = asTextList(
    patientMessages.key_messages?.length ? patientMessages.key_messages : patientReport.key_messages
  ).filter((message) => !/^your medicines may cost about/i.test(message)).slice(0, 4);
  const askCards = buildAskCards(analysis);
  const prices = medicationPricesForDisplay(analysis);
  const medCount = summary?.medication_count ?? 0;
  const age = summary?.patient?.age;
  const hasFindings = actions.length > 0 || keyMessages.length > 0;
  const sourceLinks = discussionLinks(actions);

  return (
    <div className="inline-findings patient-findings">
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">Your medication review</p>
          <h3>
            {medCount} {medCount === 1 ? "medicine" : "medicines"} reviewed
            {age != null ? ` · age ${age}` : ""}
          </h3>
          <p className="muted">
            {hasFindings
              ? "Here is what stood out from the information you shared."
              : "Use these notes to talk through your medicines with your doctor or pharmacist."}
          </p>
        </div>
      </div>

      {actions.length > 0 && (
        <div className="inline-finding-list">
          {actions.map((action) => {
            const evidenceLinks = evidenceLinksForAction(action);
            return (
              <article
                key={action.id}
                className={`inline-finding inline-finding--${(action.priority || "medium").toLowerCase()}`}
              >
                <p className="inline-finding-title">
                  {(action.medication || "A medicine").replace(/\bSTOP\b|\bHOLD\b/gi, "Review")}
                </p>
                <p className="inline-finding-plain">{patientLine(action)}</p>
                <EvidenceLinks links={evidenceLinks} />
              </article>
            );
          })}
        </div>
      )}

      {actions.length === 0 && keyMessages.length > 0 && (
        <ul className="patient-finding-notes">
          {keyMessages.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}

      <MedicationCostSection analysis={analysis} />

      {!hasFindings && askCards.length === 0 && prices.length === 0 && (
        <p className="muted">
          Bring this medicine list to your next visit so your doctor or pharmacist can review it
          with you.
        </p>
      )}

      {askCards.length > 0 && onAskQuestion && (
        <div className="patient-ask-cards">
          <p className="patient-ask-cards-title">Ask about your medicines</p>
          <div className="patient-ask-card-grid" role="group" aria-label="Suggested follow-up questions">
            {askCards.map((question) => (
              <button
                key={question}
                type="button"
                className="patient-ask-card"
                disabled={asking}
                onClick={() => onAskQuestion(question)}
              >
                {question}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="patient-cta">
        <p>
          These notes are for discussion with your doctor or pharmacist — not instructions to change
          doses on your own.
        </p>
        <EvidenceLinks links={sourceLinks} label="Links to discuss" />
      </div>
    </div>
  );
}

export default PatientFindingCards;
