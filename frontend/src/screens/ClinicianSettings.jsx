import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { DEFAULT_CLINICIAN_SETTINGS } from "../lib/clinicianWorkspace";
import { sortAuditLog } from "../lib/clinicianRegistry";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

function SettingToggle({ label, description, checked, onChange }) {
  return (
    <label className="cmc-setting-row">
      <div>
        <span className="cmc-setting-label">{label}</span>
        {description && <p className="muted">{description}</p>}
      </div>
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
    </label>
  );
}

function formatAuditAction(action) {
  const labels = {
    patient_created: "Patient created",
    patient_archived: "Patient archived",
    patient_restored: "Patient restored",
    patients_merged: "Patients merged",
    review_created: "Review created",
    review_completed: "Review completed",
    review_updated: "Review updated",
    review_draft_updated: "Draft updated",
    review_archived: "Review archived",
  };
  return labels[action] || action;
}

export default function ClinicianSettings({
  settings = DEFAULT_CLINICIAN_SETTINGS,
  auditLog = [],
  onNavigate,
  onChangeSettings,
  onResetDemoPatient,
}) {
  const entries = sortAuditLog({ auditLog });

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="settings" title="Settings" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Settings</h1>
            <p className="muted">Clinician workspace preferences.</p>
          </div>
        </header>

        <section className="cmc-settings-panel">
          <SettingToggle
            label="Show SPARC demo patient"
            description="Include the John Smith demo case on your panel for presentations."
            checked={settings.showDemoPatient !== false}
            onChange={(value) => onChangeSettings?.({ showDemoPatient: value })}
          />
          <SettingToggle
            label="Sort patients by urgency"
            description="Prioritize immediate and high-risk patients at the top of lists."
            checked={settings.sortPatientsByUrgency !== false}
            onChange={(value) => onChangeSettings?.({ sortPatientsByUrgency: value })}
          />
          <SettingToggle
            label="Create task when accepting a finding"
            description="Accepted recommendations become follow-up tasks automatically."
            checked={settings.createTaskOnAccept !== false}
            onChange={(value) => onChangeSettings?.({ createTaskOnAccept: value })}
          />
          <SettingToggle
            label="Notify inbox on finding disposition"
            description="Record accept, modify, and dismiss actions in the inbox."
            checked={settings.notifyInboxOnFinding !== false}
            onChange={(value) => onChangeSettings?.({ notifyInboxOnFinding: value })}
          />
        </section>

        {onResetDemoPatient && (
          <section className="cmc-panel-section">
            <h2 className="cmc-section-title">Demo data</h2>
            <button type="button" className="secondary-button" onClick={onResetDemoPatient}>
              Reload John Smith demo case
            </button>
          </section>
        )}

        <section className="cmc-panel-section" aria-labelledby="cmc-audit-title">
          <h2 id="cmc-audit-title" className="cmc-section-title">Audit log</h2>
          <p className="muted">Lifecycle actions are preserved for compliance review.</p>
          {entries.length === 0 ? (
            <p className="muted">No audit events yet.</p>
          ) : (
            <div className="cmc-audit-log">
              {entries.slice(0, 50).map((entry) => (
                <article key={entry.id} className="cmc-audit-entry">
                  <p className="cmc-panel-row-title">{formatPanelTimestamp(entry.timestamp)}</p>
                  <p className="cmc-panel-row-meta">{formatAuditAction(entry.action)}</p>
                  {entry.reason && <p className="cmc-panel-row-diagnoses">Reason: {entry.reason}</p>}
                  {entry.actor && <p className="muted">By: {entry.actor}</p>}
                </article>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
