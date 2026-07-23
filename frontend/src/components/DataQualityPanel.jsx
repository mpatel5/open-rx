function DataQualityPanel({ dataQuality }) {
  if (!dataQuality) {
    return null;
  }

  const missing = (dataQuality.missing || []).filter((item) => item.domain !== "Labs");
  const conflicts = dataQuality.conflicts || [];
  const blocked = dataQuality.blocked_analyses || [];

  if (missing.length === 0 && conflicts.length === 0) {
    return null;
  }

  return (
    <div className="data-quality">
      <h2>Data Quality</h2>

      {conflicts.length > 0 && (
        <div className="dq-section">
          <h3>⚠ Conflicts in the record</h3>
          <p className="muted">
            Resolve these before acting on recommendations — the record disagrees
            with itself.
          </p>
          {conflicts.map((conflict, index) => (
            <div
              className={`dq-item ${conflict.severity === "high" ? "dq-item--high" : ""}`}
              key={index}
            >
              <p className="dq-issue">{conflict.issue}</p>
              {conflict.recommendation && (
                <p className="dq-reco">→ {conflict.recommendation}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {missing.length > 0 && (
        <div className="dq-section">
          <h3>Missing information</h3>
          <ul>
            {missing.map((item, index) => (
              <li key={index}>{item.label}</li>
            ))}
          </ul>
          {blocked.length > 0 && (
            <p className="muted">
              Not fully assessed: {blocked.join(", ")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default DataQualityPanel;
