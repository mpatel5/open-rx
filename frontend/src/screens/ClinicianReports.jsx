import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { buildExecutiveWorkspaceFromReport } from "../lib/clinicalCommandCenter";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import "../styles/clinical-mission-control.css";

export default function ClinicianReports({
  completedReviews = [],
  onNavigate,
  onOpenCompletedReview,
}) {
  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="reports" title="Reports" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Reports</h1>
            <p className="muted">Completed medication reviews and clinical intelligence outputs.</p>
          </div>
        </header>

        {completedReviews.length === 0 ? (
          <div className="cmc-panel-empty">
            <p>No completed reviews yet.</p>
            <p className="muted">Finish a medication review in Mission Control and it will appear here.</p>
          </div>
        ) : (
          <div className="cmc-attention-table-wrap">
            <table className="cmc-attention-table">
              <thead>
                <tr>
                  <th scope="col">Patient</th>
                  <th scope="col">Risk</th>
                  <th scope="col">Findings</th>
                  <th scope="col">Reviewed</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {completedReviews.map((row) => {
                  let executive = { overallRisk: "Unknown", findingCount: "—" };
                  try {
                    executive = buildExecutiveWorkspaceFromReport(row.caseEntry?.report || {});
                  } catch {
                    // Keep the row visible even if one saved report cannot be summarized.
                  }
                  return (
                    <tr key={row.id}>
                      <th scope="row">{row.display?.name || "Patient"}</th>
                      <td>{typeof executive.overallRisk === "string" ? executive.overallRisk : "Unknown"}</td>
                      <td>{executive.findingCount ?? "—"}</td>
                      <td>{formatPanelTimestamp(row.summary?.lastReviewedAt)}</td>
                      <td>
                        <button
                          type="button"
                          className="secondary-button cmc-attention-action"
                          onClick={() => onOpenCompletedReview(row)}
                        >
                          Open
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}
