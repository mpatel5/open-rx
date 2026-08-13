import { useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import SubmissionMessageThread from "../components/SubmissionMessageThread";
import {
  listClinicianSubmissionMessages,
  postClinicianSubmissionMessage,
} from "../api";
import { sortInbox } from "../lib/clinicianWorkspace";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

export default function ClinicianInbox({
  workspace,
  submissions = [],
  loading = false,
  error = null,
  onNavigate,
  onOpenCase,
  onOpenSubmission,
  onMarkRead,
}) {
  const items = sortInbox(workspace);
  const [selectedSubmissionId, setSelectedSubmissionId] = useState(null);
  const selectedSubmission = submissions.find((item) => item.id === selectedSubmissionId) || null;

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
                <button
                  key={submission.id}
                  type="button"
                  className={`cmc-panel-row${submission.status === "viewed" ? "" : " cmc-panel-row--unread"}`}
                  onClick={() => {
                    setSelectedSubmissionId(submission.id);
                    onOpenSubmission?.(submission);
                  }}
                >
                  <div className="cmc-panel-row-main">
                    <p className="cmc-panel-row-title">New medication review</p>
                    <p className="cmc-panel-row-meta">{submission.patientName || "Patient"}</p>
                    <p className="cmc-panel-row-diagnoses">
                      {submission.medicationCount ?? "—"} medicines · {submission.status === "viewed" ? "Viewed" : "Awaiting Review"}
                    </p>
                  </div>
                  <div className="cmc-panel-row-side">
                    <span className={`cmc-priority-chip cmc-priority-chip--${submission.severity || "low"}`}>
                      {submission.severity === "high" ? "🟠 High" : submission.severity === "medium" ? "🟡 Medium" : "🟢 Low"}
                    </span>
                    <p className="cmc-panel-row-time">{formatPanelTimestamp(submission.submittedAt)}</p>
                  </div>
                </button>
              ))}
            </div>
          )}
          {selectedSubmission && (
            <SubmissionMessageThread
              submission={selectedSubmission}
              role="clinician"
              loadMessages={listClinicianSubmissionMessages}
              sendMessage={postClinicianSubmissionMessage}
            />
          )}
        </section>

        {items.length > 0 && (
          <section className="cmc-panel-section" aria-labelledby="clinical-activity-title">
            <h2 id="clinical-activity-title" className="cmc-section-title">Clinical activity</h2>
            <div className="cmc-panel-list">
              {items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`cmc-panel-row${item.read ? "" : " cmc-panel-row--unread"}`}
                  onClick={() => {
                    onMarkRead?.(item.id);
                    onOpenCase?.(item.caseId);
                  }}
                >
                  <div className="cmc-panel-row-main">
                    <p className="cmc-panel-row-title">{item.title}</p>
                    <p className="cmc-panel-row-meta">{item.patientName || "Patient"}</p>
                    {item.body && <p className="cmc-panel-row-diagnoses">{item.body}</p>}
                  </div>
                  <div className="cmc-panel-row-side">
                    <p className="cmc-panel-row-time">{formatPanelTimestamp(item.createdAt)}</p>
                  </div>
                </button>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
