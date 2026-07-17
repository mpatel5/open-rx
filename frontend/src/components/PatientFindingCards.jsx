const PRIORITY_RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };

function sortActions(actions) {
  return [...(actions || [])].sort(
    (a, b) => (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
  );
}

function patientLine(action) {
  return (
    action.plain_language
    || action.reason
    || action.action
    || "Something about this medicine may need a closer look."
  );
}

function missingLabels(dataQuality) {
  return (dataQuality?.missing || [])
    .map((item) => item.label || item.key)
    .filter(Boolean)
    .slice(0, 4);
}

function PatientFindingCards({ analysis }) {
  const summary = analysis?.summary;
  const actions = sortActions(summary?.actions).slice(0, 6);
  const dq = summary?.data_quality;
  const missing = missingLabels(dq);
  const medCount = summary?.medication_count ?? 0;
  const age = summary?.patient?.age;

  return (
    <div className="inline-findings patient-findings">
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">Your medication review</p>
          <h3>
            {medCount} {medCount === 1 ? "medicine" : "medicines"} reviewed
            {age != null ? ` · age ${age}` : ""}
          </h3>
          {missing.length > 0 ? (
            <p className="muted">
              Extra details that could sharpen this further: {missing.join(", ")}.
            </p>
          ) : (
            <p className="muted">Reviewed with the information you shared.</p>
          )}
        </div>
      </div>

      {actions.length === 0 ? (
        <p className="muted">
          I didn’t find urgent safety issues from what you shared. Bring this list to your next
          visit with your doctor or pharmacist so they can double-check it with you.
        </p>
      ) : (
        <div className="inline-finding-list">
          {actions.map((action) => (
            <article
              key={action.id}
              className={`inline-finding inline-finding--${(action.priority || "medium").toLowerCase()}`}
            >
              <p className="inline-finding-title">
                {(action.medication || "A medicine").replace(/\bSTOP\b|\bHOLD\b/gi, "Review")}
              </p>
              <p className="inline-finding-plain">{patientLine(action)}</p>
            </article>
          ))}
        </div>
      )}

      <p className="patient-cta">
        These notes are for discussion with your doctor or pharmacist — not instructions to change
        doses on your own.
      </p>
    </div>
  );
}

export default PatientFindingCards;
