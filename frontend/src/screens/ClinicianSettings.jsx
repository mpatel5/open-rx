import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { DEFAULT_CLINICIAN_SETTINGS } from "../lib/clinicianWorkspace";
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

export default function ClinicianSettings({
  settings = DEFAULT_CLINICIAN_SETTINGS,
  onNavigate,
  onChangeSettings,
  onResetDemoPatient,
}) {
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
      </main>
    </div>
  );
}
