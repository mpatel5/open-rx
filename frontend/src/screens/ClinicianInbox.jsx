import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { sortInbox } from "../lib/clinicianWorkspace";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

export default function ClinicianInbox({
  workspace,
  onNavigate,
  onOpenCase,
  onMarkRead,
}) {
  const items = sortInbox(workspace);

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

        {items.length === 0 ? (
          <div className="cmc-panel-empty"><p>No inbox messages yet.</p></div>
        ) : (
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
        )}
      </main>
    </div>
  );
}
