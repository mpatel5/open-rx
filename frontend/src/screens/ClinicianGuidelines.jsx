import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import "../styles/clinical-mission-control.css";

export default function ClinicianTasks({ onNavigate }) {
  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail
        activeId="tasks"
        title="Tasks"
        onNavigate={onNavigate}
      />
      <main className="cmc-workspace cmc-panel-home">
        <h1 className="cmc-patient-name">Tasks</h1>
        <p className="muted">
          Follow-up work items created from findings will appear here. This view is separate from patient records.
        </p>
      </main>
    </div>
  );
}
