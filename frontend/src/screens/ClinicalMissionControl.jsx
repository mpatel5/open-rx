import { useEffect, useMemo, useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import PatientHeader from "../components/clinical/PatientHeader";
import MetricStrip from "../components/clinical/MetricStrip";
import PatientInfoRail from "../components/clinical/PatientInfoRail";
import PriorityFinding from "../components/clinical/PriorityFinding";
import CmcEvidenceList from "../components/clinical/CmcEvidenceList";
import SupportingGuidelinesDrawer from "../components/clinical/SupportingGuidelinesDrawer";
import IntentShortcuts from "../components/clinical/IntentShortcuts";
import ClinicianSaveCaseControl from "../components/clinical/ClinicianSaveCaseControl";
import PreventiveCareSection from "../components/preventive/PreventiveCareSection.jsx";
import ClinicianSubstanceScreeningPanel from "../components/substance/ClinicianSubstanceScreeningPanel.jsx";
import ScopedAssistantPanel from "../components/clinical/ScopedAssistantPanel";
import {
  assistantContextFromReport,
  buildMissionControlModel,
  formatCurrency,
  scopedPromptForFinding,
} from "../lib/clinicalMissionControl";
import { printWithBodyClass } from "../lib/printDocument.js";
import "../styles/clinical-mission-control.css";

const PRINT_BODY_CLASS = "print-clinician-findings";

const FINDING_BANDS = [
  { key: "immediate", label: "Immediate" },
  { key: "review", label: "Review" },
  { key: "monitor", label: "Monitor" },
  { key: "continue", label: "Continue" },
];

function ExecutiveSummarySection({ executive, metrics }) {
  if (!executive) return null;

  return (
    <section className="cmc-executive-summary" aria-labelledby="cmc-executive-title">
      <div className="cmc-section-heading">
        <h2 id="cmc-executive-title" className="cmc-section-title">Executive summary</h2>
        <p className="muted">Clinical intelligence overview for this visit.</p>
      </div>
      <div className="cmc-executive-grid">
        <article className="cmc-executive-card">
          <p className="cmc-metric-label">Overall risk</p>
          <p className="cmc-executive-risk">{executive.overallRisk}</p>
        </article>
        <article className="cmc-executive-card">
          <p className="cmc-metric-label">Findings</p>
          <p className="cmc-metric-value">{executive.findingCount}</p>
        </article>
        <article className="cmc-executive-card">
          <p className="cmc-metric-label">Immediate review</p>
          <p className="cmc-metric-value">{executive.immediateReviewCount}</p>
        </article>
        <article className="cmc-executive-card">
          <p className="cmc-metric-label">Medication burden</p>
          <p className="cmc-metric-value">{executive.pillBurden || "—"}</p>
        </article>
        <article className="cmc-executive-card">
          <p className="cmc-metric-label">Est. annual savings</p>
          <p className="cmc-metric-value">
            {formatCurrency(metrics?.estimatedAnnualSavings)}
          </p>
        </article>
      </div>
    </section>
  );
}

function ClinicalStorySection({ story, onAsk }) {
  if (!story) return null;

  return (
    <section className="cmc-clinical-story" aria-labelledby="cmc-story-title">
      <div className="cmc-section-heading">
        <h2 id="cmc-story-title" className="cmc-section-title">Clinical story</h2>
        <button type="button" className="secondary-button no-print" onClick={onAsk}>
          Explain this story
        </button>
      </div>
      <div className="cmc-story-body">
        {story.split(/\n{2,}/).map((paragraph) => (
          <p key={paragraph.slice(0, 40)}>{paragraph.trim()}</p>
        ))}
      </div>
    </section>
  );
}

function ImmediateActionsSection({ actions }) {
  if (!actions?.length) return null;

  return (
    <section className="cmc-immediate-actions" aria-labelledby="cmc-immediate-title">
      <h2 id="cmc-immediate-title" className="cmc-section-title">Immediate actions</h2>
      <ul className="cmc-action-checklist">
        {actions.map((action) => (
          <li key={typeof action === "string" ? action : String(action?.title || action?.id || "action")}>
            {typeof action === "string" ? action : (action?.title || action?.text || "Review")}
          </li>
        ))}
      </ul>
    </section>
  );
}

function FindingsByBandSection({
  bands,
  expandedId,
  dispositions,
  onToggle,
  onAccept,
  onModify,
  onDismiss,
  onViewEvidence,
  onViewSupportingGuidelines,
  onAskOpenRx,
}) {
  const hasFindings = FINDING_BANDS.some(({ key }) => bands?.[key]?.length);
  if (!hasFindings) {
    return (
      <section className="cmc-priorities" aria-labelledby="cmc-priorities-title">
        <h2 id="cmc-priorities-title" className="cmc-section-title">Clinical findings</h2>
        <p className="muted">No actionable findings — regimen looks appropriate.</p>
      </section>
    );
  }

  return (
    <section className="cmc-priorities" aria-labelledby="cmc-priorities-title">
      <h2 id="cmc-priorities-title" className="cmc-section-title">Clinical findings</h2>
      {FINDING_BANDS.map(({ key, label }) => {
        const findings = bands?.[key] || [];
        if (!findings.length) return null;
        return (
          <div key={key} className="cmc-finding-band">
            <h3 className="cmc-finding-band-title">{label}</h3>
            <div className="cmc-findings-list">
              {findings.map((finding) => (
                <PriorityFinding
                  key={finding.id}
                  finding={finding}
                  expanded={expandedId === finding.id}
                  disposition={dispositions[finding.id]}
                  onToggle={() => onToggle(finding.id)}
                  onAccept={() => onAccept(finding)}
                  onModify={() => onModify(finding)}
                  onDismiss={() => onDismiss(finding)}
                  onViewEvidence={() => onViewEvidence(finding)}
                  onViewSupportingGuidelines={() => onViewSupportingGuidelines(finding)}
                  onAskOpenRx={() => onAskOpenRx(finding)}
                />
              ))}
            </div>
          </div>
        );
      })}
    </section>
  );
}

function MedicationReviewSection({ cards }) {
  if (!cards?.length) return null;

  return (
    <section className="cmc-medication-review" aria-labelledby="cmc-med-review-title">
      <h2 id="cmc-med-review-title" className="cmc-section-title">Medication review</h2>
      <div className="cmc-med-review-list">
        {cards.map((card) => (
          <details key={card.name} className="cmc-med-review-card">
            <summary>
              <span className="cmc-med-review-name">{card.name}</span>
              <span className="cmc-med-review-disposition">{card.disposition}</span>
            </summary>
            <div className="cmc-med-review-body">
              {card.benefits?.length > 0 && (
                <div>
                  <p className="cmc-recommendation-label">Benefits</p>
                  <ul>{card.benefits.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}
              {card.concerns?.length > 0 && (
                <div>
                  <p className="cmc-recommendation-label">Concerns</p>
                  <ul>{card.concerns.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}
              {card.interactionCount > 0 && (
                <p className="cmc-med-review-meta">Interactions: {card.interactionCount}</p>
              )}
              {card.monitoring?.length > 0 && (
                <div>
                  <p className="cmc-recommendation-label">Monitoring</p>
                  <ul>{card.monitoring.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}
              {card.evidence?.length > 0 && (
                <div>
                  <p className="cmc-recommendation-label">Evidence</p>
                  <CmcEvidenceList items={card.evidence} />
                </div>
              )}
            </div>
          </details>
        ))}
      </div>
    </section>
  );
}

function ClinicalTimelineSection({ timeline }) {
  if (!timeline?.length) return null;

  return (
    <section className="cmc-timeline" aria-labelledby="cmc-timeline-title">
      <h2 id="cmc-timeline-title" className="cmc-section-title">Clinical timeline</h2>
      {timeline.map((section) => (
        <div key={section.label} className="cmc-timeline-band">
          <h3>{section.label}</h3>
          <ul>
            {section.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

export default function ClinicalMissionControl({
  report,
  intakeProfile,
  clinicianName = null,
  patientDisplayName = null,
  caseId = null,
  savedDispositions = {},
  onDispositionChange,
  onNavigate,
  onDraftNote,
  submission = null,
  onSubmissionDecision,
  onBack,
  onSaveCase,
  onArchiveCase,
  savedCaseName = "",
  caseSaved = false,
  savingCase = false,
}) {
  const model = useMemo(
    () => {
      try {
        return buildMissionControlModel(report, intakeProfile, {
          displayName: patientDisplayName || savedCaseName || null,
        });
      } catch {
        return buildMissionControlModel({ summary: {} }, intakeProfile, {
          displayName: patientDisplayName || savedCaseName || "Patient",
        });
      }
    },
    [report, intakeProfile, patientDisplayName, savedCaseName]
  );
  const assistantContext = useMemo(
    () => assistantContextFromReport(report, intakeProfile, model.patientInfo),
    [report, intakeProfile, model.patientInfo]
  );

  const [expandedId, setExpandedId] = useState(model.findings[0]?.id || null);
  const [dispositions, setDispositions] = useState(savedDispositions);
  const [assistantScope, setAssistantScope] = useState(null);
  const [supportingGuidelinesScope, setSupportingGuidelinesScope] = useState(null);
  const [submissionBusy, setSubmissionBusy] = useState(false);
  const [submissionError, setSubmissionError] = useState(null);

  useEffect(() => {
    setDispositions(savedDispositions);
  }, [caseId, savedDispositions]);

  function applyDisposition(finding, status) {
    setDispositions((current) => ({ ...current, [finding.id]: status }));
    onDispositionChange?.(finding, status);
  }

  function toggleFinding(id) {
    setExpandedId((current) => (current === id ? null : id));
  }

  function openAssistantScope(scope) {
    setAssistantScope(scope);
  }

  function handleAccept(finding) {
    applyDisposition(finding, "accepted");
    openAssistantScope({
      id: `accept-${finding.id}`,
      label: `Accepted: ${finding.title}`,
      prompt: `I accepted this recommendation: ${finding.recommendation}. Summarize documentation I should add to the chart.`,
    });
  }

  function handleModify(finding) {
    applyDisposition(finding, "modified");
    openAssistantScope({
      id: `modify-${finding.id}`,
      label: `Modify: ${finding.title}`,
      prompt: `Help me modify this recommendation while keeping the clinical goal: ${finding.recommendation}. Reason: ${finding.reason}`,
    });
  }

  function handleDismiss(finding) {
    applyDisposition(finding, "dismissed");
    setExpandedId((current) => (current === finding.id ? null : current));
  }

  function handleViewSupportingGuidelines(finding) {
    if (!finding.supportingGuidelines?.length) return;
    setExpandedId(finding.id);
    setSupportingGuidelinesScope({
      findingId: finding.id,
      findingTitle: finding.title,
      guidelines: finding.supportingGuidelines,
    });
  }

  function handleGuidelineSource(guideline) {
    const url = guideline.originalSourceUrl || guideline.navigationUrl;
    if (url) {
      window.open(url, "_blank", "noopener,noreferrer");
      return;
    }
    openAssistantScope({
      id: `guideline-source-${guideline.id}`,
      label: guideline.guidelineDisplay || guideline.guideline || "Guideline source",
      prompt: `Open the source document for ${guideline.guidelineDisplay || guideline.guideline}.`,
    });
  }

  function handleGuidelineCriterion(guideline) {
    openAssistantScope({
      id: `guideline-criterion-${guideline.id}`,
      label: `Extracted criterion: ${guideline.guidelineDisplay || guideline.guideline}`,
      prompt: [
        `Show the extracted criterion for ${guideline.guidelineDisplay || guideline.guideline}.`,
        guideline.criterionId ? `Criterion ID: ${guideline.criterionId}` : null,
        guideline.excerpt ? `Excerpt: ${guideline.excerpt}` : null,
      ].filter(Boolean).join("\n"),
    });
  }

  function handleGuidelineProvenance(guideline) {
    openAssistantScope({
      id: `guideline-provenance-${guideline.id}`,
      label: `Knowledge provenance: ${guideline.guidelineDisplay || guideline.guideline}`,
      prompt: [
        "Summarize knowledge provenance for this supporting guideline.",
        guideline.knowledgeSnapshotId ? `Snapshot: ${guideline.knowledgeSnapshotId}` : null,
        guideline.sourceProvenance ? `Retrieved from: ${guideline.sourceProvenance}` : null,
      ].filter(Boolean).join("\n"),
    });
  }

  function handleViewEvidence(finding) {
    setExpandedId(finding.id);
    const link = finding.evidence?.find((item) => item.url);
    if (link?.url) {
      window.open(link.url, "_blank", "noopener,noreferrer");
      return;
    }
    openAssistantScope({
      id: `evidence-${finding.id}`,
      label: finding.kind === "cost"
        ? `Cost evidence: ${finding.title}`
        : `Evidence: ${finding.title}`,
      prompt: scopedPromptForFinding(finding),
    });
  }

  function handleAskOpenRx(finding) {
    setExpandedId(finding.id);
    openAssistantScope({
      id: `ask-${finding.id}`,
      label: finding.title,
      prompt: scopedPromptForFinding(finding),
    });
  }

  function handleIntent(intent) {
    openAssistantScope({
      id: intent.id,
      label: intent.label,
      prompt: intent.prompt,
    });
  }

  function handleExplainStory() {
    openAssistantScope({
      id: "clinical-story",
      label: "Clinical story",
      prompt: [
        "Explain this patient's clinical story in plain language for a busy clinician.",
        model.executive?.clinicalStory || "",
        "Tie the narrative to the prioritized findings and what to do first.",
      ].join("\n\n"),
    });
  }

  async function acceptSubmission() {
    if (!submission?.id || !onSubmissionDecision || submissionBusy) return;
    setSubmissionBusy(true);
    setSubmissionError(null);
    try {
      await onSubmissionDecision(submission, "accept");
    } catch (err) {
      setSubmissionError(err?.message || "Could not accept this review request.");
    } finally {
      setSubmissionBusy(false);
    }
  }

  return (
    <div className="cmc-shell">
      <ClinicianNavRail
        activeId="patients"
        title="Clinical Mission Control"
        onNavigate={onNavigate}
        footerAction={onNavigate ? (
          <button
            type="button"
            className="secondary-button cmc-nav-back"
            onClick={() => onNavigate({ id: "dashboard", screen: "clinician-home" })}
          >
            Dashboard
          </button>
        ) : null}
      />

      <main className="cmc-workspace">
        <div className="cmc-workspace-toolbar no-print">
          {clinicianName && (
            <p className="cmc-dashboard-clinician cmc-workspace-clinician">{clinicianName}</p>
          )}
          <div className="cmc-workspace-actions">
            {onBack && (
              <button type="button" className="secondary-button" onClick={onBack}>
                Back to patient record
              </button>
            )}
            <ClinicianSaveCaseControl
              report={report}
              intakeProfile={intakeProfile}
              caseId={caseId}
              savedName={savedCaseName}
              caseSaved={caseSaved}
              saving={savingCase}
              onSave={onSaveCase}
              onArchive={onArchiveCase}
            />
            {onDraftNote && (
              <button type="button" className="secondary-button" onClick={onDraftNote}>
                Draft note
              </button>
            )}
            <button
              type="button"
              className="secondary-button"
              onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
            >
              Print
            </button>
          </div>
        </div>

        {submission && (
          <section className="cmc-submission-review-banner no-print" aria-label="Patient review request">
            <div>
              <strong>{submission.status === "completed"
                ? "Review completed"
                : submission.status === "accepted"
                  ? "Review accepted"
                  : "Patient requested your review"}</strong>
              <p>{submission.status === "completed"
                ? "Your completed note was sent to the patient."
                : submission.status === "accepted"
                  ? "Review the findings, then draft a note and send it to the patient."
                  : "Accept this request to message the patient and send back a completed note."}</p>
            </div>
            {(submission.status === "submitted" || submission.status === "viewed") && (
              <button
                type="button"
                className="primary-button"
                disabled={submissionBusy}
                onClick={acceptSubmission}
              >
                {submissionBusy ? "Accepting…" : "Accept review"}
              </button>
            )}
            {submission.status === "accepted" && onDraftNote && (
              <button type="button" className="primary-button" onClick={onDraftNote}>
                Draft note to patient
              </button>
            )}
          </section>
        )}
        {submissionError && <p className="error-banner no-print" role="alert">{submissionError}</p>}

        <div className="cmc-report-print-root">
        <PatientHeader patient={model.patient} />
        <MetricStrip metrics={model.metrics} findings={model.findings} />
        <ExecutiveSummarySection executive={model.executive} metrics={model.metrics} />
        <ClinicalStorySection story={model.executive?.clinicalStory} onAsk={handleExplainStory} />
        <ImmediateActionsSection actions={model.immediateActions} />
        <PreventiveCareSection
          model={model.preventiveCare}
          onAskOpenRx={openAssistantScope}
        />
        <ClinicianSubstanceScreeningPanel
          report={report?.result?.substance_related_risk_report || null}
          clinicianReviewId={caseId || report?.summary?.clinician_review_id || null}
          patientId={
            report?.summary?.patient?.id
            || report?.summary?.patient?.patient_id
            || null
          }
        />
        <FindingsByBandSection
          bands={model.findingBands}
          expandedId={expandedId}
          dispositions={dispositions}
          onToggle={toggleFinding}
          onAccept={handleAccept}
          onModify={handleModify}
          onDismiss={handleDismiss}
          onViewEvidence={handleViewEvidence}
          onViewSupportingGuidelines={handleViewSupportingGuidelines}
          onAskOpenRx={handleAskOpenRx}
        />
        <MedicationReviewSection cards={model.medicationReviews} />
        <ClinicalTimelineSection timeline={model.timeline} />

        {model.integrityWarnings?.length > 0 && (
          <section className="cmc-integrity-warnings" aria-label="Data integrity warnings">
            {model.integrityWarnings.map((warning) => (
              <p key={`${warning.code}-${warning.issue || warning.message}`} className="cmc-integrity-warning">
                {warning.message}
              </p>
            ))}
          </section>
        )}

        <div className="no-print">
          <IntentShortcuts onSelectIntent={handleIntent} />
        </div>

        {assistantScope && (
          <div className="no-print">
          <ScopedAssistantPanel
            scope={assistantScope}
            report={report}
            assistantContext={assistantContext}
            onClose={() => setAssistantScope(null)}
          />
          </div>
        )}

        {supportingGuidelinesScope && (
          <div className="no-print">
          <SupportingGuidelinesDrawer
            findingTitle={supportingGuidelinesScope.findingTitle}
            guidelines={supportingGuidelinesScope.guidelines}
            onClose={() => setSupportingGuidelinesScope(null)}
            onViewSource={handleGuidelineSource}
            onViewCriterion={handleGuidelineCriterion}
            onViewProvenance={handleGuidelineProvenance}
          />
          </div>
        )}
        </div>
      </main>

      <PatientInfoRail patientInfo={model.patientInfo} />
    </div>
  );
}
