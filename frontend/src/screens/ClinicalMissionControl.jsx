import { useMemo, useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import PatientHeader from "../components/clinical/PatientHeader";
import MetricStrip from "../components/clinical/MetricStrip";
import PatientInfoRail from "../components/clinical/PatientInfoRail";
import PriorityFinding from "../components/clinical/PriorityFinding";
import IntentShortcuts from "../components/clinical/IntentShortcuts";
import ScopedAssistantPanel from "../components/clinical/ScopedAssistantPanel";
import {
  assistantContextFromReport,
  buildMissionControlModel,
  scopedPromptForFinding,
} from "../lib/clinicalMissionControl";
import "../styles/clinical-mission-control.css";

export default function ClinicalMissionControl({
  report,
  intakeProfile,
  onNavigate,
  onOpenFullReport,
  onDraftNote,
  onNewReview,
}) {
  const model = useMemo(
    () => buildMissionControlModel(report, intakeProfile),
    [report, intakeProfile]
  );
  const assistantContext = useMemo(
    () => assistantContextFromReport(report, intakeProfile, model.patientInfo),
    [report, intakeProfile, model.patientInfo]
  );

  const [expandedId, setExpandedId] = useState(model.findings[0]?.id || null);
  const [dispositions, setDispositions] = useState({});
  const [assistantScope, setAssistantScope] = useState(null);

  function toggleFinding(id) {
    setExpandedId((current) => (current === id ? null : id));
  }

  function setDisposition(id, status) {
    setDispositions((current) => ({ ...current, [id]: status }));
  }

  function openAssistantScope(scope) {
    setAssistantScope(scope);
  }

  function handleAccept(finding) {
    setDisposition(finding.id, "accepted");
    openAssistantScope({
      id: `accept-${finding.id}`,
      label: `Accepted: ${finding.title}`,
      prompt: `I accepted this recommendation: ${finding.recommendation}. Summarize documentation I should add to the chart.`,
    });
  }

  function handleModify(finding) {
    setDisposition(finding.id, "modified");
    openAssistantScope({
      id: `modify-${finding.id}`,
      label: `Modify: ${finding.title}`,
      prompt: `Help me modify this recommendation while keeping the clinical goal: ${finding.recommendation}. Reason: ${finding.reason}`,
    });
  }

  function handleDismiss(finding) {
    setDisposition(finding.id, "dismissed");
    setExpandedId((current) => (current === finding.id ? null : current));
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
            onClick={() => onNavigate({ id: "patients", screen: "clinician-home" })}
          >
            All patients
          </button>
        ) : null}
      />

      <main className="cmc-workspace">
        <div className="cmc-workspace-toolbar no-print">
          <div className="cmc-workspace-actions">
            {onOpenFullReport && (
              <button type="button" className="secondary-button" onClick={onOpenFullReport}>
                Full findings dashboard
              </button>
            )}
            {onDraftNote && (
              <button type="button" className="secondary-button" onClick={onDraftNote}>
                Draft note
              </button>
            )}
            {onNewReview && (
              <button type="button" className="primary-button" onClick={onNewReview}>
                Review another patient
              </button>
            )}
          </div>
        </div>

        <PatientHeader patient={model.patient} />
        <MetricStrip metrics={model.metrics} findings={model.findings} />

        <section className="cmc-priorities" aria-labelledby="cmc-priorities-title">
          <h2 id="cmc-priorities-title" className="cmc-section-title">Today&apos;s priorities</h2>
          {model.findings.length === 0 ? (
            <p className="muted">No actionable findings — regimen looks appropriate.</p>
          ) : (
            <div className="cmc-findings-list">
              {model.findings.map((finding) => (
                <PriorityFinding
                  key={finding.id}
                  finding={finding}
                  expanded={expandedId === finding.id}
                  disposition={dispositions[finding.id]}
                  onToggle={() => toggleFinding(finding.id)}
                  onAccept={() => handleAccept(finding)}
                  onModify={() => handleModify(finding)}
                  onDismiss={() => handleDismiss(finding)}
                  onViewEvidence={() => handleViewEvidence(finding)}
                  onAskOpenRx={() => handleAskOpenRx(finding)}
                />
              ))}
            </div>
          )}
        </section>

        <IntentShortcuts onSelectIntent={handleIntent} />

        {assistantScope && (
          <ScopedAssistantPanel
            scope={assistantScope}
            report={report}
            assistantContext={assistantContext}
            onClose={() => setAssistantScope(null)}
          />
        )}
      </main>

      <PatientInfoRail patientInfo={model.patientInfo} />
    </div>
  );
}
