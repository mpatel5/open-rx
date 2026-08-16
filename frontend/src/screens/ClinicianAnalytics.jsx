import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import { buildPanelAnalytics } from "../lib/clinicianWorkspace";
import { formatCurrency } from "../lib/clinicalMissionControl";
import "../styles/clinical-mission-control.css";

function AnalyticsCard({ label, value }) {
  return (
    <article className="cmc-dashboard-metric">
      <p className="cmc-metric-label">{label}</p>
      <p className="cmc-metric-value">{value}</p>
    </article>
  );
}

export default function ClinicianAnalytics({
  attentionRows = [],
  workspace,
  onNavigate,
}) {
  let analytics = {
    totalPatients: 0,
    immediateRisks: 0,
    highPriorityPatients: 0,
    openTasks: 0,
    unreadInbox: 0,
    acceptedFindings: 0,
    estimatedAnnualSavings: null,
    findingsByCategory: {},
  };
  try {
    analytics = buildPanelAnalytics(attentionRows, workspace);
  } catch {
    // Keep the dashboard visible even if one row cannot be summarized.
  }
  const categoryRows = Object.entries(analytics.findingsByCategory || {});

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="analytics" title="Analytics" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header">
          <div>
            <h1 className="cmc-patient-name">Analytics</h1>
            <p className="muted">Panel-level clinical intelligence metrics.</p>
          </div>
        </header>

        <section className="cmc-dashboard-metrics" aria-label="Panel analytics">
          <AnalyticsCard label="Patients on panel" value={analytics.totalPatients} />
          <AnalyticsCard label="Immediate risks" value={analytics.immediateRisks} />
          <AnalyticsCard label="High priority" value={analytics.highPriorityPatients} />
          <AnalyticsCard label="Open tasks" value={analytics.openTasks} />
          <AnalyticsCard label="Unread inbox" value={analytics.unreadInbox} />
          <AnalyticsCard label="Accepted findings" value={analytics.acceptedFindings} />
          <AnalyticsCard
            label="Est. annual savings"
            value={formatCurrency(analytics.estimatedAnnualSavings)}
          />
        </section>

        {attentionRows.length === 0 && (
          <div className="cmc-panel-empty">
            <p>No completed reviews to chart yet.</p>
            <p className="muted">Finish a medication review in Mission Control and panel metrics will populate here.</p>
          </div>
        )}

        {categoryRows.length > 0 && (
          <section className="cmc-panel-section" aria-labelledby="cmc-findings-by-category">
            <h2 id="cmc-findings-by-category" className="cmc-section-title">Findings by category</h2>
            <div className="cmc-attention-table-wrap">
              <table className="cmc-attention-table">
                <thead>
                  <tr>
                    <th scope="col">Category</th>
                    <th scope="col">Count</th>
                  </tr>
                </thead>
                <tbody>
                  {categoryRows.map(([category, count]) => (
                    <tr key={category}>
                      <th scope="row">{category.replace(/_/g, " ")}</th>
                      <td>{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
