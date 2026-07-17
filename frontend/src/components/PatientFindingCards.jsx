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

function asTextList(items) {
  return (items || [])
    .map((item) => {
      if (typeof item === "string") return item.trim();
      if (item && typeof item === "object") {
        return String(item.text || item.label || item.question || "").trim();
      }
      return "";
    })
    .filter(Boolean);
}

function PatientFindingCards({ analysis }) {
  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const actions = sortActions(summary?.actions).slice(0, 6);
  const keyMessages = asTextList(patientReport.key_messages).filter((message) => {
    // Cost-only blurbs are fine as support, but shouldn't be the only "finding".
    return !/^your medicines may cost about/i.test(message);
  }).slice(0, 4);
  const questions = asTextList(patientReport.questions_for_your_doctor).slice(0, 4);
  const medCount = summary?.medication_count ?? 0;
  const age = summary?.patient?.age;
  const hasFindings = actions.length > 0 || keyMessages.length > 0;

  return (
    <div className="inline-findings patient-findings">
      <div className="inline-findings-header">
        <div>
          <p className="inline-findings-kicker">Your medication review</p>
          <h3>
            {medCount} {medCount === 1 ? "medicine" : "medicines"} reviewed
            {age != null ? ` · age ${age}` : ""}
          </h3>
          <p className="muted">
            {hasFindings
              ? "Here is what stood out from the information you shared."
              : "Use these notes to talk through your medicines with your doctor or pharmacist."}
          </p>
        </div>
      </div>

      {actions.length > 0 && (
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

      {actions.length === 0 && keyMessages.length > 0 && (
        <ul className="patient-finding-notes">
          {keyMessages.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}

      {questions.length > 0 && (
        <div className="patient-finding-questions">
          <p className="patient-finding-questions-title">Questions to ask your doctor or pharmacist</p>
          <ul>
            {questions.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </div>
      )}

      {!hasFindings && questions.length === 0 && (
        <p className="muted">
          Bring this medicine list to your next visit so your doctor or pharmacist can review it
          with you.
        </p>
      )}

      <p className="patient-cta">
        These notes are for discussion with your doctor or pharmacist — not instructions to change
        doses on your own.
      </p>
    </div>
  );
}

export default PatientFindingCards;
