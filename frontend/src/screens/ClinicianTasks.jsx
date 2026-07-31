import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { openTasks } from "../lib/clinicianWorkspace";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

export default function ClinicianTasks({
  workspace,
  onNavigate,
  onOpenCase,
  onCompleteTask,
}) {
  const tasks = openTasks(workspace);

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="tasks" title="Tasks" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Tasks</h1>
            <p className="muted">Follow-up work created from accepted findings.</p>
          </div>
        </header>

        {tasks.length === 0 ? (
          <div className="cmc-panel-empty">
            <p>No open tasks. Accept a finding in Mission Control to create one.</p>
          </div>
        ) : (
          <div className="cmc-panel-list">
            {tasks.map((task) => (
              <article key={task.id} className="cmc-task-card">
                <div className="cmc-task-card-main">
                  <p className="cmc-panel-row-title">{task.title}</p>
                  <p className="cmc-panel-row-meta">{task.patientName}</p>
                  {task.recommendation && (
                    <p className="cmc-panel-row-diagnoses">{task.recommendation}</p>
                  )}
                  <p className="cmc-panel-row-time">
                    Created {formatPanelTimestamp(task.createdAt)}
                  </p>
                </div>
                <div className="cmc-task-card-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => onOpenCase?.(task.caseId)}
                  >
                    Open patient
                  </button>
                  <button
                    type="button"
                    className="primary-button"
                    onClick={() => onCompleteTask?.(task.id)}
                  >
                    Mark complete
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
