import { useState } from "react";
import { evidenceLinksForAction, evidenceProvenanceLabel, medlineplusConsistencyNote } from "../lib/evidenceLinks";
import {
  askCardText,
  buildAskCards,
  cheaperAlternativesForDisplay,
  COST_PLUS_DRUGS_URL,
  costPriceSource,
  formatMonthlyCost,
  medicationPricesForDisplay,
} from "../lib/patientAskCards";
import { patientFacingError } from "../lib/patientFacingError";
import MedicationCostCard from "./MedicationCostCard";
import PatientPreventiveSection from "./preventive/PatientPreventiveSection.jsx";
import PatientReviewSaveActions from "./PatientReviewSaveActions";
import MedicationAbuseAlertModal from "./substance/MedicationAbuseAlertModal.jsx";
import {
  ensureGuestScreeningContextId,
  isSubstanceRelatedRiskAction,
} from "../lib/substanceScreening.js";
import {
  attachMedicationAbuseAlertToAnalysis,
  isMedicationAbuseAlertCompleted,
  medicationAbuseAlertScreeningResult,
} from "../lib/medicationAbuseAlert.js";
import {
  buildPatientFindingSections,
  computeReviewCompleteness,
  patientActionsFromAnalysis,
} from "../lib/patientReviewPresentation";
import {
  buildUspstfPreventiveCareModel,
  preventiveCareReportFromAnalysis,
} from "../lib/uspstfPreventiveCare.js";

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
      if (!link?.url) continue;
      const key = String(link.url).toLowerCase();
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

function CheaperAlternativesBlock({ analysis }) {
  const alternatives = cheaperAlternativesForDisplay(analysis);
  if (!alternatives?.suggestions?.length) return null;

  return (
    <div className="patient-cheaper-alternatives" aria-label="Cheaper alternatives">
      <p className="patient-cheaper-alternatives-title">{alternatives.headline}</p>
      <ul className="patient-cheaper-list">
        {alternatives.suggestions.map((item) => {
          const key = [
            item.kind,
            item.alternative_name,
            ...(item.replaces || []),
          ].join("|");
          const altAmount = formatMonthlyCost(item.alternative_monthly_cost);
          const savings = formatMonthlyCost(item.estimated_monthly_savings);
          return (
            <li key={key} className="patient-cheaper-row">
              <p className="patient-cheaper-heading">
                {item.title || item.alternative_name}
              </p>
              <p className="patient-cheaper-plain">
                {item.plain_language
                  || "Ask your doctor or pharmacist whether a lower-cost option fits your regimen."}
              </p>
              {(altAmount || savings) && (
                <p className="muted patient-cheaper-meta">
                  {altAmount ? `About ${altAmount}/mo cash estimate` : null}
                  {altAmount && savings ? " · " : null}
                  {savings ? `about ${savings}/mo less than separate fills` : null}
                  {" · "}
                  <a
                    href={item.url || COST_PLUS_DRUGS_URL}
                    className="finding-evidence-link"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {item.price_source || "Cost Plus Drugs"}
                  </a>
                </p>
              )}
            </li>
          );
        })}
      </ul>
      {alternatives.coverage_note && (
        <p className="muted patient-cost-note">{alternatives.coverage_note}</p>
      )}
    </div>
  );
}

function MedicationCostSection({ analysis }) {
  const prices = medicationPricesForDisplay(analysis);
  const cheaper = cheaperAlternativesForDisplay(analysis);
  if (!prices.length && !cheaper?.suggestions?.length) return null;

  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const costNote =
    summary?.cost?.cost_note
    || summary?.patient_messages?.cost_note
    || patientReport.cost_note;
  const monthlyTotal = summary?.cost?.estimated_monthly_regimen_cost;
  const pricedCount = prices.filter((item) => item.has_price).length;
  return (
    <section className="patient-summary-section" aria-label="Cost">
      <p className="patient-summary-section-title">Cost</p>
      {prices.length > 0 && (
        <>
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
            {monthlyTotal != null && pricedCount > 0
              ? ` · about ${formatMonthlyCost(monthlyTotal)}/month total`
              : ""}
          </p>
          <ul className="patient-cost-list">
            {prices.map((price) => (
              <MedicationCostCard key={price.medication} price={price} />
            ))}
          </ul>
        </>
      )}
      <CheaperAlternativesBlock analysis={analysis} />
      {costNote && <p className="muted patient-cost-note">{costNote}</p>}
    </section>
  );
}

function FindingArticle({ action }) {
  const evidenceLinks = evidenceLinksForAction(action);
  // Only show a plain source string when there are no clickable links —
  // never duplicate DailyMed/MedlinePlus above the Source block.
  const provenanceFallback =
    evidenceLinks.length === 0 ? evidenceProvenanceLabel(action) : null;
  const mpNote = medlineplusConsistencyNote(action);
  const isImmediate = String(action.urgency || "").toLowerCase() === "immediate"
    || String(action.priority || "").toLowerCase() === "critical";
  return (
    <article
      className={`inline-finding inline-finding--${(action.priority || "medium").toLowerCase()}${isImmediate ? " inline-finding--immediate" : ""}`}
    >
      {(isImmediate || action.urgency) && (
        <div className="finding-badges">
          {isImmediate && <span className="badge badge--critical">Immediate Action</span>}
          {!isImmediate && action.urgency && (
            <span className="badge badge--plain">{action.urgency}</span>
          )}
        </div>
      )}
      <p className="inline-finding-title">
        {(action.medication || "A medicine").replace(/\bSTOP\b|\bHOLD\b/gi, "Review")}
      </p>
      <p className="inline-finding-plain">{patientLine(action)}</p>
      {provenanceFallback && (
        <p className="finding-provenance" aria-label="Evidence source">
          {provenanceFallback}
        </p>
      )}
      <EvidenceLinks links={evidenceLinks} />
      {mpNote && (
        <p className="muted finding-medlineplus-note">{mpNote}</p>
      )}
    </article>
  );
}

function PatientFindingCards({
  analysis,
  onAskQuestion,
  asking,
  onPrint,
  variant = "full",
  guestSessionId,
  clinicianReviewId = null,
  onAnalysisUpdate = null,
  onRequestSaveReview,
  saveNaming = false,
  saveNameDraft = "",
  onSaveNameDraftChange,
  onConfirmSaveReview,
  onCancelSaveReview,
  accountPrompt = false,
  onCreateAccount,
  onSignIn,
  onCancelAccountPrompt,
  savedReviewName = "",
  reviewSaved = false,
  onSubmitToClinician,
  patientToken = null,
  onRequireSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
  inlineAskAnswers = {},
}) {
  const [expandedQuestions, setExpandedQuestions] = useState(() => new Set());
  const [askAnswers, setAskAnswers] = useState({});
  const [abuseAlertOpen, setAbuseAlertOpen] = useState(false);
  const resolvedGuestSessionId = guestSessionId || ensureGuestScreeningContextId();
  const costOnly = variant === "cost";
  const newMedFocus = variant === "new_med";
  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const patientMessages = summary?.patient_messages || {};
  const rawActions = costOnly
    ? []
    : sortActions(patientActionsFromAnalysis(analysis)).slice(0, 8);
  // Filter substance-dedicated findings so they do not reappear as generic cards
  // (patient surfaces no longer mount Medicine and substance safety).
  const actions = (rawActions || []).filter((action) => !isSubstanceRelatedRiskAction(action));
  const abuseAlertCompleted = isMedicationAbuseAlertCompleted(analysis);
  const showAbuseAlert = !costOnly && Boolean(analysis);
  const sections = costOnly ? [] : buildPatientFindingSections(actions);
  const keyMessages = costOnly
    ? []
    : asTextList(
      patientMessages.key_messages?.length ? patientMessages.key_messages : patientReport.key_messages
    ).filter((message) => !/^your medicines may cost about/i.test(message)).slice(0, 4);
  const askCards = costOnly ? [] : buildAskCards(analysis);
  const prices = medicationPricesForDisplay(analysis);
  const cheaper = cheaperAlternativesForDisplay(analysis);
  const medCount = summary?.medication_count ?? 0;
  const medCountLabel = `${medCount} ${medCount === 1 ? "medicine" : "medicines"}`;
  const age = summary?.patient?.age;
  const hasFindings = actions.length > 0 || keyMessages.length > 0;
  const sourceLinks = costOnly ? [] : discussionLinks(actions);
  const completeness = costOnly
    ? null
    : computeReviewCompleteness({
      profile: summary?.intake_profile || {},
      analysis,
    });
  const newMedication = summary?.intake_profile?.newMedication
    || analysis?.result?.intake_profile?.newMedication;

  // Cost section is rendered once at the end via MedicationCostSection;
  // omit a duplicate cost bucket of actions when prices are shown separately.
  const findingSections = sections.filter((section) => section.id !== "cost");
  const immediateSections = findingSections.filter((section) => section.id === "immediate");
  const medicationSections = findingSections.filter((section) => section.id === "medication");
  const secondaryFindingSections = findingSections.filter(
    (section) => !["immediate", "medication", "cost"].includes(section.id),
  );
  const hasCostContent = prices.length > 0 || Boolean(cheaper?.suggestions?.length);
  const preventiveCare = costOnly
    ? null
    : buildUspstfPreventiveCareModel(preventiveCareReportFromAnalysis(analysis));

  async function openAskCard(question) {
    if (!question || !onAskQuestion) return;
    // Once opened, stay expanded — do not collapse on re-click.
    setExpandedQuestions((prev) => {
      if (prev.has(question)) return prev;
      const next = new Set(prev);
      next.add(question);
      return next;
    });
    const cached = askAnswers[question];
    if (cached?.text && !cached.streaming && !cached.error) return;
    if (asking || cached?.streaming) return;

    setAskAnswers((prev) => ({
      ...prev,
      [question]: { text: "", streaming: true, evidence: [], error: false },
    }));
    try {
      const result = await onAskQuestion(question, {
        onDelta: (soFar) => {
          setAskAnswers((prev) => ({
            ...prev,
            [question]: {
              ...(prev[question] || {}),
              text: soFar,
              streaming: true,
              error: false,
            },
          }));
        },
      });
      setAskAnswers((prev) => ({
        ...prev,
        [question]: {
          text:
            (result && result.text)
            || prev[question]?.text
            || "I can only talk about what’s in this review. Ask your doctor or pharmacist for anything else.",
          streaming: false,
          evidence: Array.isArray(result?.evidence) ? result.evidence : [],
          error: false,
        },
      }));
    } catch (err) {
      setAskAnswers((prev) => ({
        ...prev,
        [question]: {
          text: patientFacingError(err),
          streaming: false,
          evidence: [],
          error: true,
        },
      }));
    }
  }

  return (
    <div className={`inline-findings patient-findings${costOnly ? " patient-findings--cost" : ""}`}>
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">
            {costOnly
              ? "Lower-cost options"
              : newMedFocus || newMedication
                ? "New medication check"
                : "Your medication review"}
          </p>
          {!costOnly && (
            <h3>
              {newMedication
                ? (
                  <>
                    {newMedication} with your regimen
                    {age != null ? ` · age ${age}` : ""}
                  </>
                )
                : (
                  <>
                    Review of {medCountLabel}
                    {age != null ? ` · age ${age}` : ""}
                  </>
                )}
            </h3>
          )}
          <p className="muted">
            {costOnly
              ? (
                hasCostContent
                  ? "Cash estimates and cheaper alternatives to discuss with your doctor or pharmacist."
                  : "We could not find cash price estimates for these medicines. A pharmacist can help compare options."
              )
              : newMedication
                ? `Focused on how ${newMedication} fits with the rest of your medicines.`
                : (
                  hasFindings
                    ? "Here is what stood out from the information you shared."
                    : "Use these notes to talk through your medicines with your doctor or pharmacist."
                )}
          </p>
          {completeness && (
            <div className="review-completeness" aria-label="Medication review completeness">
              <p className="review-completeness-score">
                Medication Review Completeness {completeness.percent}%
              </p>
              <ul className="review-completeness-list">
                {completeness.checklist.map((item) => (
                  <li
                    key={item.id}
                    className={item.complete ? "review-completeness-item--done" : ""}
                  >
                    <span aria-hidden="true">{item.complete ? "✓" : "○"}</span>
                    {item.label}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {!costOnly && immediateSections.map((section) => (
        <section
          key={section.id}
          className="patient-summary-section"
          aria-label={section.title}
        >
          <p className="patient-summary-section-title">{section.title}</p>
          <div className="inline-finding-list">
            {section.actions.map((action) => (
              <FindingArticle key={action.id} action={action} />
            ))}
          </div>
        </section>
      ))}

      {!costOnly && medicationSections.map((section) => (
        <section
          key={section.id}
          className="patient-summary-section"
          aria-label={section.title}
        >
          <p className="patient-summary-section-title">{section.title}</p>
          <div className="inline-finding-list">
            {section.actions.map((action) => (
              <FindingArticle key={action.id} action={action} />
            ))}
          </div>
        </section>
      ))}

      {!costOnly && actions.length === 0 && keyMessages.length > 0 && (
        <section className="patient-summary-section" aria-label="Medication Review">
          <p className="patient-summary-section-title">Medication Review</p>
          <ul className="patient-finding-notes">
            {keyMessages.map((message) => (
              <li key={message}>{message}</li>
            ))}
          </ul>
        </section>
      )}

      {!costOnly && actions.length > 0 && keyMessages.length > 0 && (() => {
        const notes = keyMessages
          .filter((message) => !actions.some((action) => (
            String(action.plain_language || "").trim() === message
          )))
          .slice(0, 3);
        if (!notes.length) return null;
        return (
          <section className="patient-summary-section" aria-label="Medication Review notes">
            <p className="patient-summary-section-title">Medication Review</p>
            <ul className="patient-finding-notes">
              {notes.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          </section>
        );
      })()}

      {!costOnly && <PatientPreventiveSection model={preventiveCare} />}

      {!costOnly && secondaryFindingSections.map((section) => (
        <section
          key={section.id}
          className="patient-summary-section"
          aria-label={section.title}
        >
          <p className="patient-summary-section-title">{section.title}</p>
          <div className="inline-finding-list">
            {section.actions.map((action) => (
              <FindingArticle key={action.id} action={action} />
            ))}
          </div>
        </section>
      ))}

      <MedicationCostSection analysis={analysis} />

      {!hasFindings && askCards.length === 0 && !hasCostContent && (
        <p className="muted">
          Bring this medicine list to your next visit so your doctor or pharmacist can review it
          with you.
        </p>
      )}

      {askCards.length > 0 && (
        <div
          className="patient-ask-cards"
          id="patient-questions-to-ask"
          tabIndex={-1}
        >
          <p className="patient-ask-cards-title">Questions to Ask</p>
          {onAskQuestion ? (
            <div className="patient-ask-card-grid no-print" role="list" aria-label="Suggested follow-up questions">
              {askCards.map((card) => {
                const question = askCardText(card);
                const expanded = expandedQuestions.has(question);
                const answer = askAnswers[question] || inlineAskAnswers[question];
                return (
                  <article
                    key={question}
                    className={`patient-ask-card${expanded ? " patient-ask-card--expanded" : ""}`}
                  >
                    <button
                      type="button"
                      className="patient-ask-card-toggle"
                      aria-expanded={expanded}
                      disabled={asking}
                      onClick={() => openAskCard(question)}
                    >
                      <span className="patient-ask-card-question">{question}</span>
                      <span className="patient-ask-card-chevron" aria-hidden="true">
                        {expanded ? "▾" : "▸"}
                      </span>
                    </button>
                    {expanded && (
                      <div className="patient-ask-card-answer" role="region" aria-live="polite">
                        {answer?.streaming && !answer?.text ? (
                          <p className="muted">Looking that up…</p>
                        ) : (
                          <p>{answer?.text || "Looking that up…"}</p>
                        )}
                        {answer?.evidence?.length > 0 && (
                          <EvidenceLinks links={answer.evidence} />
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          ) : null}
          <ul className="patient-ask-cards-print print-only" aria-hidden={Boolean(onAskQuestion)}>
            {askCards.map((card) => {
              const question = askCardText(card);
              const answer = askAnswers[question] || inlineAskAnswers[question];
              return (
                <li key={question}>
                  {question}
                  {answer?.text && <p>{answer.text}</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="patient-cta" id="questions-for-your-doctor" tabIndex={-1}>
        <p>
          These notes are for discussion with your doctor or pharmacist — not instructions to change
          doses on your own.
        </p>
        {!costOnly && <EvidenceLinks links={sourceLinks} label="Links to discuss" />}
      </div>

      <PatientReviewSaveActions
        onRequestSaveReview={onRequestSaveReview}
        saveNaming={saveNaming}
        saveNameDraft={saveNameDraft}
        onSaveNameDraftChange={onSaveNameDraftChange}
        onConfirmSaveReview={onConfirmSaveReview}
        onCancelSaveReview={onCancelSaveReview}
        accountPrompt={accountPrompt}
        onCreateAccount={onCreateAccount}
        onSignIn={onSignIn}
        onCancelAccountPrompt={onCancelAccountPrompt}
        savedReviewName={savedReviewName}
        reviewSaved={reviewSaved}
        onPrint={onPrint}
        onSubmitToClinician={onSubmitToClinician}
        patientToken={patientToken}
        onRequireSignIn={onRequireSignIn}
        existingSubmission={existingSubmission}
        onViewInbox={onViewInbox}
        onMedicationAbuseAlert={showAbuseAlert ? () => setAbuseAlertOpen(true) : null}
        medicationAbuseAlertCompleted={abuseAlertCompleted}
        medicationAbuseAlertDisabled={!analysis}
      />

      {showAbuseAlert && (
        <MedicationAbuseAlertModal
          open={abuseAlertOpen}
          onClose={() => setAbuseAlertOpen(false)}
          guestSessionId={resolvedGuestSessionId}
          clinicianReviewId={clinicianReviewId}
          audience="patient"
          completedResult={medicationAbuseAlertScreeningResult(analysis)}
          onCompleted={(screeningResult) => {
            if (!screeningResult || !analysis) return;
            const next = attachMedicationAbuseAlertToAnalysis(analysis, screeningResult);
            onAnalysisUpdate?.(next);
          }}
          onSubmitToClinician={onSubmitToClinician}
          onRequestSaveReview={onRequestSaveReview}
          reviewSaved={reviewSaved}
          patientToken={patientToken}
          onRequireSignIn={onRequireSignIn}
          onCreateAccount={onCreateAccount}
          onSignIn={onSignIn}
          existingSubmission={existingSubmission}
          onViewInbox={onViewInbox}
        />
      )}
    </div>
  );
}

export default PatientFindingCards;
