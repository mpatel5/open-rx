function ActionDashboard({ result }) {
  if (!result) {
    return null;
  }

  const contraindications =
    result.contraindication_report?.contraindications || [];

  const interactions =
    result.interaction_report?.interactions || [];

  const interactionCount =
    result.interaction_report?.interaction_count || interactions.length;

  const overallSeverity =
    result.contraindication_report?.overall_severity ||
    result.interaction_report?.severity ||
    "unknown";

  return (
    <div className="action-dashboard">
      <h2>Action Dashboard</h2>

      <div className="action-summary">
        <div>
          <p>Overall Severity</p>
          <h3>{overallSeverity.toUpperCase()}</h3>
        </div>

        <div>
          <p>Interactions</p>
          <h3>{interactionCount}</h3>
        </div>

        <div>
          <p>Contraindications</p>
          <h3>{contraindications.length}</h3>
        </div>
      </div>

      {contraindications.length > 0 && (
        <div className="action-section">
          <h3>🚨 Contraindications</h3>

          {contraindications.map((item, index) => (
            <div className="action-card high-risk" key={index}>
              <p className="action-label">High Priority</p>
              <h4>{item.medication || "Medication"}</h4>
              <p>{item.finding_ref || "Contraindication finding"}</p>
            </div>
          ))}
        </div>
      )}


    </div>
  );
}

export default ActionDashboard;