import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import "../styles/clinical-mission-control.css";

export default function ClinicianGuidelines({ onNavigate }) {
  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="guidelines"
        title="Guidelines"
        onNavigate={onNavigate}
      />
      <main className="cmc-workspace cmc-panel-home">
        <h1 className="cmc-patient-name">Guidelines</h1>
        <p className="muted">
          Guideline references surfaced in findings are available from each patient&apos;s Mission Control view.
        </p>
      </main>
    </div>
  );
}
