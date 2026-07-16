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

function PatientFindingCards({ analysis }) {
  const summary = analysis?.summary;
  const actions = sortActions(summary?.actions).slice(0, 6);
  const dq = summary?.data_quality;

  return (
    <div className="inline-findings patient-findings">
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">For you to discuss</p>
          <h3>
            {summary?.patient?.name || "Your medicines"}
            {summary?.patient?.age != null ? `, age ${summary.patient.age}` : ""}
          </h3>
          <p className="muted">
            {summary?.medication_count ?? 0} medicines reviewed
            {dq?.completeness_pct != null
              ? ` · Some details were missing (${dq.completeness_pct}% complete)`
              : ""}
          </p>
        </div>
      </div>

      {actions.length === 0 ? (
        <p className="muted">
          Nothing urgent jumped out from this list. Still bring your medicines to your next visit.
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
        These notes are for conversation with your doctor or pharmacist — not instructions to change
        doses on your own.
      </p>
    </div>
  );
}

export default PatientFindingCards;
