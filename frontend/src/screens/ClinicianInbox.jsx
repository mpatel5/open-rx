import { useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import SubmissionConversation from "../components/SubmissionConversation";
import { sortInbox } from "../lib/clinicianWorkspace";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

const DISMISSABLE_SUBMISSION_STATUSES = new Set(["declined", "completed"]);

export default function ClinicianInbox({
  workspace,
  submissions = [],
  loading = false,
  error = null,
  onNavigate,
  onOpenCase,
  onOpenSubmission,
  onDecision,
  onLoadMessages,
  onSendMessage,
  onDownloadCompletionPdf,
  onMarkRead,
  onDismissSubmission,
  onDeleteActivity,
}) {
  const items = sortInbox(workspace);
  const [decisionBusyId, setDecisionBusyId] = useState(null);
  const [dismissBusyId, setDismissBusyId] = useState(null);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [pdfBusyId, setPdfBusyId] = useState(null);
  const [pdfError, setPdfError] = useState(null);

  async function decide(submission, action) {
    setDecisionBusyId(submission.id);
    try {
      await onDecision?.(submission, action);
      if (action === "decline") setActiveConversationId(null);
    } finally {
      setDecisionBusyId(null);
    }
  }

  async function dismiss(submission) {
    if (!window.confirm("Remove this request from your inbox? The patient will still see it.")) {
      return;
    }
    setDismissBusyId(submission.id);
    try {
      await onDismissSubmission?.(submission);
      setActiveConversationId((current) => (current === submission.id ? null : current));
    } finally {
      setDismissBusyId(null);
    }
  }

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="inbox" title="Inbox" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Inbox</h1>
            <p className="muted">Finding activity and review notifications.</p>
          </div>
        </header>

        <section className="cmc-panel-section" aria-labelledby="patient-submissions-title">
          <h2 id="patient-submissions-title" className="cmc-section-title">Patient submissions</h2>
          {loading && <div className="cmc-panel-empty"><p>Loading submissions…</p></div>}
          {error && <p className="error-banner" role="alert">{error}</p>}
          {!loading && !error && submissions.length === 0 && (
            <div className="cmc-panel-empty"><p>No patient submissions yet.</p></div>
          )}
          {!loading && submissions.length > 0 && (
            <div className="cmc-panel-list">
              {submissions.map((submission) => (
                <article
                  key={submission.id}
                  className={`cmc-panel-row${submission.status === "submitted" ? " cmc-panel-row--unread" : ""}`}
                >
                  <div className="cmc-panel-row-main">
                    <p className="cmc-panel-row-title">New medication review</p>
                    <p className="cmc-panel-row-meta">{submission.patientName || "Patient"}</p>
                    <p className="cmc-panel-row-diagnoses">
                      {submission.medicationCount ?? "—"} medicines · {{
                        submitted: "Awaiting response",
                        viewed: "Awaiting response",
                        accepted: "Accepted",
                        declined: "Declined",
                        completed: "Completed",
                      }[submission.status] || "Awaiting response"}
                    </p>
                  </div>
                  <div className="cmc-panel-row-side">
                    <span className={`cmc-priority-chip cmc-priority-chip--${submission.severity || "low"}`}>
                      {submission.severity === "high" ? "🟠 High" : submission.severity === "medium" ? "🟡 Medium" : "🟢 Low"}
                    </span>
                    <p className="cmc-panel-row-time">{formatPanelTimestamp(submission.submittedAt)}</p>
                  </div>
                  <div className="cmc-submission-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => onOpenSubmission?.(submission)}
                    >
                      Open review
                    </button>
                    {(submission.status === "submitted" || submission.status === "viewed") && (
                      <>
                        <button
                          type="button"
                          className="primary-button"
                          disabled={decisionBusyId === submission.id}
                          onClick={() => decide(submission, "accept")}
                        >
                          Accept
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={decisionBusyId === submission.id}
                          onClick={() => decide(submission, "decline")}
                        >
                          Decline
                        </button>
                      </>
                    )}
                    {(submission.status === "accepted" || submission.status === "completed") && (
                      <button
                        type="button"
                        className="secondary-button"
                        aria-expanded={activeConversationId === submission.id}
                        onClick={() => setActiveConversationId((current) => (
                          current === submission.id ? null : submission.id
                        ))}
                      >
                        {activeConversationId === submission.id ? "Close messages" : "Message patient"}
                      </button>
                    )}
                    {submission.status === "completed" && submission.hasCompletionPdf && (
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={pdfBusyId === submission.id}
                        onClick={async () => {
                          if (!onDownloadCompletionPdf) return;
                          setPdfBusyId(submission.id);
                          setPdfError(null);
                          try {
                            await onDownloadCompletionPdf(submission.id);
                          } catch (err) {
                            setPdfError(err?.message || "Could not download the note PDF.");
                          } finally {
                            setPdfBusyId(null);
                          }
                        }}
                      >
                        {pdfBusyId === submission.id ? "Preparing PDF…" : "Download note PDF"}
                      </button>
                    )}
                    {DISMISSABLE_SUBMISSION_STATUSES.has(submission.status) && (
                      <button
                        type="button"
                        className="secondary-button cmc-save-case-delete"
                        disabled={dismissBusyId === submission.id}
                        onClick={() => dismiss(submission)}
                      >
                        {dismissBusyId === submission.id ? "Removing…" : "Delete"}
                      </button>
                    )}
                  </div>
                  {pdfError && activeConversationId === submission.id && (
                    <p className="error-banner" role="alert">{pdfError}</p>
                  )}
                  {submission.status === "declined" && submission.decisionNote && (
                    <p className="muted cmc-submission-note">{submission.decisionNote}</p>
                  )}
                  {activeConversationId === submission.id
                    && (submission.status === "accepted" || submission.status === "completed") && (
                    <SubmissionConversation
                      submission={submission}
                      viewerRole="clinician"
                      onLoad={onLoadMessages}
                      onSend={onSendMessage}
                    />
                  )}
                </article>
              ))}
            </div>
          )}
        </section>

        {items.length > 0 && (
          <section className="cmc-panel-section" aria-labelledby="clinical-activity-title">
            <h2 id="clinical-activity-title" className="cmc-section-title">Clinical activity</h2>
            <div className="cmc-panel-list">
              {items.map((item) => (
                <article
                  key={item.id}
                  className={`cmc-panel-row${item.read ? "" : " cmc-panel-row--unread"}`}
                >
                  <button
                    type="button"
                    className="cmc-panel-row-main"
                    onClick={() => {
                      onMarkRead?.(item.id);
                      onOpenCase?.(item.caseId);
                    }}
                  >
                    <p className="cmc-panel-row-title">{item.title}</p>
                    <p className="cmc-panel-row-meta">{item.patientName || "Patient"}</p>
                    {item.body && <p className="cmc-panel-row-diagnoses">{item.body}</p>}
                  </button>
                  <div className="cmc-panel-row-side">
                    <p className="cmc-panel-row-time">{formatPanelTimestamp(item.createdAt)}</p>
                    <button
                      type="button"
                      className="secondary-button cmc-save-case-delete"
                      onClick={() => {
                        if (!window.confirm("Remove this notification from your inbox?")) return;
                        onDeleteActivity?.(item);
                      }}
                    >
                      Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
