import { useState } from "react";
import SummaryCards from "../components/SummaryCards";
import ClinicianSaveCaseControl from "../components/clinical/ClinicianSaveCaseControl";
import DataQualityPanel from "../components/DataQualityPanel";
import MissingLabsPanel from "../components/MissingLabsPanel";
import InteractionTable from "../components/InteractionTable";
import MedicationTable from "../components/MedicationTable";
import AssistantBox from "../components/AssistantBox";
import ClinicianSubstanceScreeningPanel from "../components/substance/ClinicianSubstanceScreeningPanel.jsx";
import ClinicianOpioidSafetyTrajectoryPanel from "../components/substance/ClinicianOpioidSafetyTrajectoryPanel.jsx";
import NoteBuilder from "./NoteBuilder";
import { printWithBodyClass } from "../lib/printDocument.js";

const PRINT_BODY_CLASS = "print-clinician-findings";
const PRIORITY_RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };

function sortActions(actions) {
  return [...(actions || [])].sort(
    (a, b) => (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
  );
}

function priorityClass(priority) {
  return `finding-card--${(priority || "medium").toLowerCase()}`;
}

function ClinicianReport({
  report,
  intakeProfile,
  onNewReview,
  onDraftNote,
  onRerunAnalysis,
  rerunning = false,
  embedded = false,
  caseSaved = false,
  saveNaming = false,
  saveNameDraft = "",
  onSaveNameDraftChange,
  onConfirmSaveCase,
  onCancelSaveCase,
  onRequestSaveCase,
  savedCaseName = "",
  caseId = null,
  onSaveCase,
  onArchiveCase,
  savingCase = false,
}) {
  const summary = report.summary;
  const result = report.result;
  const actions = sortActions(summary.actions);
  const [selectedId, setSelectedId] = useState(actions[0]?.id || null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [hasGeneratedNote, setHasGeneratedNote] = useState(false);
  const selected = actions.find((a) => a.id === selectedId) || null;
  const substanceRiskReport = result?.substance_related_risk_report || null;

  function closeNotePanel() {
    setNoteOpen(false);
    setHasGeneratedNote(false);
  }

  return (
    <div className={`report-screen${embedded ? " report-screen--embedded" : ""}`}>
      <div className="clinician-findings-print-root">
      {!embedded && (
        <div className="report-header">
          <div>
            <h2>Findings dashboard</h2>
            <p className="muted">
              {summary.patient?.name || "Unknown patient"}
              {summary.patient?.age != null && `, ${summary.patient.age}`}
              {summary.patient?.sex && ` ${summary.patient.sex}`}
              {" · "}
              {summary.medication_count} medications
            </p>
          </div>
          <div className="report-actions no-print">
            {onSaveCase && (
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
            )}
            <button
              className="secondary-button"
              type="button"
              onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
            >
              Print
            </button>
            <button className="secondary-button" onClick={onNewReview}>
              Review another patient
            </button>
            <button className="primary-button" onClick={onDraftNote}>Draft note →</button>
          </div>
        </div>
      )}

      <SummaryCards summary={summary} />
      <MissingLabsPanel
        report={report}
        intakeProfile={intakeProfile}
        onRerun={onRerunAnalysis}
        busy={rerunning}
      />
      <DataQualityPanel dataQuality={summary.data_quality} />

      <div className="findings-layout">
        <div className="findings-list">
          <h3>Prioritized findings ({actions.length})</h3>
          {actions.length === 0 && (
            <p className="muted">No actionable findings — regimen looks appropriate.</p>
          )}
          {actions.map((action) => (
            <button
              key={action.id}
              className={`finding-card ${priorityClass(action.priority)} ${
                action.id === selectedId ? "finding-card--selected" : ""
              }`}
              onClick={() => setSelectedId(action.id)}
            >
              <span className="finding-badges">
                <span className={`badge badge--${(action.priority || "").toLowerCase()}`}>
                  {action.priority}
                </span>
                <span className="badge badge--plain">{action.urgency}</span>
                {action.confidence != null && (
                  <span className="badge badge--plain">{action.confidence}%</span>
                )}
              </span>
              <span className="finding-title">{action.action}</span>
              <span className="finding-reason">{action.reason}</span>
            </button>
          ))}
        </div>

        <div className="finding-detail">
          {selected ? (
            <>
              <h3>{selected.action}</h3>
              <p className="detail-meta">
                {selected.priority} priority · {selected.urgency} · Confidence{" "}
                {selected.confidence != null ? `${selected.confidence}%` : "—"}
                {selected.confidence_label && ` (${selected.confidence_label})`}
              </p>

              <h4>Clinical reasoning</h4>
              <p>{selected.reason || "—"}</p>

              {selected.expected_benefit && (
                <>
                  <h4>Expected benefit</h4>
                  <p>{selected.expected_benefit}</p>
                </>
              )}

              {selected.risk_if_ignored && (
                <>
                  <h4>Risk if not addressed</h4>
                  <p>{selected.risk_if_ignored}</p>
                </>
              )}

              {selected.monitoring?.length > 0 && (
                <>
                  <h4>Monitoring</h4>
                  <ul>
                    {selected.monitoring.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </>
              )}

              {selected.alternatives?.length > 0 && (
                <>
                  <h4>Alternatives</h4>
                  <ul>
                    {selected.alternatives.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </>
              )}

              {selected.evidence?.length > 0 && (
                <>
                  <h4>Evidence</h4>
                  <ul>
                    {selected.evidence.map((item, index) => {
                      const url = item.url || item.reference_url;
                      return (
                        <li key={index}>
                          {url ? (
                            <a href={url} target="_blank" rel="noreferrer">
                              {item.source || "Source"} ↗
                            </a>
                          ) : (
                            item.source || item.source_type || "Source"
                          )}
                          {item.type && <span className="muted"> · {item.type}</span>}
                          {item.year && <span className="muted"> · {item.year}</span>}
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
            </>
          ) : (
            <p className="muted">Select a finding to see details.</p>
          )}
        </div>
      </div>

      <ClinicianSubstanceScreeningPanel
        report={substanceRiskReport}
        clinicianReviewId={caseId || report?.summary?.clinician_review_id || null}
        patientId={summary?.patient?.id || summary?.patient?.patient_id || null}
      />
      <ClinicianOpioidSafetyTrajectoryPanel report={substanceRiskReport} />

      <InteractionTable result={result} />
      <MedicationTable medications={summary.medications} />
      {!embedded && <AssistantBox report={report} audience="clinician" />}

      {embedded && noteOpen && (
        <NoteBuilder
          embedded
          report={report}
          onHasNoteChange={setHasGeneratedNote}
        />
      )}

      {embedded && (
        <div
          className={`report-embedded-actions no-print${
            noteOpen ? " report-embedded-actions--with-note" : ""
          }`}
        >
          {saveNaming ? (
            <>
              {noteOpen && (
                <div className="report-embedded-actions-row">
                  {hasGeneratedNote ? (
                    <button
                      className="secondary-button"
                      type="button"
                      onClick={closeNotePanel}
                    >
                      Hide note
                    </button>
                  ) : (
                    <button
                      className="secondary-button"
                      type="button"
                      onClick={closeNotePanel}
                    >
                      Close
                    </button>
                  )}
                  <button
                    className="secondary-button"
                    type="button"
                    onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
                  >
                    Print
                  </button>
                </div>
              )}
              <form
                className="report-save-case-row"
                onSubmit={(event) => {
                  event.preventDefault();
                  onConfirmSaveCase?.();
                }}
              >
                <label className="report-save-case-field">
                  <span>Case name</span>
                  <input
                    type="text"
                    value={saveNameDraft}
                    onChange={(event) => onSaveNameDraftChange?.(event.target.value)}
                    placeholder="e.g. 78F warfarin polypharmacy"
                    maxLength={80}
                    autoFocus
                  />
                </label>
                <div className="report-save-case-buttons">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={onCancelSaveCase}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="primary-button"
                    disabled={!saveNameDraft.trim()}
                  >
                    Save
                  </button>
                </div>
              </form>
            </>
          ) : (
            <>
              <div className="report-embedded-actions-row">
                {!noteOpen ? (
                  <>
                    <button
                      className="secondary-button"
                      type="button"
                      onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
                    >
                      Print
                    </button>
                    {onRequestSaveCase && (
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={onRequestSaveCase}
                        disabled={caseSaved}
                      >
                        {caseSaved
                          ? (savedCaseName ? `Saved · ${savedCaseName}` : "Saved")
                          : "Save case"}
                      </button>
                    )}
                    <button
                      className="primary-button"
                      type="button"
                      onClick={() => setNoteOpen(true)}
                    >
                      Generate Clinical Note
                    </button>
                  </>
                ) : (
                  <>
                    {hasGeneratedNote ? (
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={closeNotePanel}
                      >
                        Hide note
                      </button>
                    ) : (
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={closeNotePanel}
                      >
                        Close
                      </button>
                    )}
                    <button
                      className="secondary-button"
                      type="button"
                      onClick={() => printWithBodyClass(PRINT_BODY_CLASS)}
                    >
                      Print
                    </button>
                  </>
                )}
              </div>
              {noteOpen && onRequestSaveCase && (
                <div className="report-embedded-actions-save">
                  <button
                    className="secondary-button"
                    type="button"
                    onClick={onRequestSaveCase}
                    disabled={caseSaved}
                  >
                    {caseSaved
                      ? (savedCaseName ? `Saved · ${savedCaseName}` : "Saved")
                      : "Save case"}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {!embedded && (
        <details className="raw-json no-print">
          <summary>Raw JSON</summary>
          <pre>{JSON.stringify(report, null, 2)}</pre>
        </details>
      )}
      </div>
    </div>
  );
}

export default ClinicianReport;
