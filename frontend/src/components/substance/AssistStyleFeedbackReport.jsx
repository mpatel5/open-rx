/**
 * ASSIST-inspired patient feedback report for TAPS View Report.
 */
export default function AssistStyleFeedbackReport({ report }) {
  if (!report?.substances?.length) {
    return (
      <p className="muted">No screening substance results are available yet.</p>
    );
  }

  return (
    <div className="assist-feedback-report" aria-label={report.title}>
      <header className="assist-feedback-report-intro">
        <h4 className="assist-feedback-report-title">{report.title}</h4>
        {report.subtitle ? <p className="muted">{report.subtitle}</p> : null}
      </header>

      <section
        className="assist-feedback-score-table-wrap"
        aria-labelledby="assist-feedback-score-table-title"
      >
        <h5 id="assist-feedback-score-table-title">{report.scoreTableTitle}</h5>
        <table className="assist-feedback-score-table">
          <thead>
            <tr>
              <th scope="col">Substance</th>
              <th scope="col">Score</th>
              <th scope="col">Risk level</th>
            </tr>
          </thead>
          <tbody>
            {report.substances.map((row) => (
              <tr key={row.id}>
                <td>{row.name}</td>
                <td>{row.score == null || Number.isNaN(row.score) ? "—" : row.score}</td>
                <td>
                  <span
                    className={`assist-feedback-risk-pill assist-feedback-risk-pill--${row.risk}`}
                  >
                    {row.riskLabel}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section
        className="assist-feedback-meanings"
        aria-labelledby="assist-feedback-meanings-title"
      >
        <h5 id="assist-feedback-meanings-title">{report.meaningsTitle}</h5>
        <ul className="assist-feedback-meanings-list">
          {report.meanings.map((item) => (
            <li key={item.risk}>
              <strong>{item.label}:</strong>
              {" "}
              {item.text}
            </li>
          ))}
        </ul>
      </section>

      <div className="assist-feedback-substance-list">
        {report.substances.map((row) => (
          <article
            key={`${row.id}-detail`}
            className="assist-feedback-substance-card"
            aria-label={`${row.name} feedback`}
          >
            <header className="assist-feedback-substance-header">
              <h5>{row.name}</h5>
              <p className="assist-feedback-risk-line">
                Your risk of experiencing these harms is:
              </p>
              <div
                className="assist-feedback-risk-ticks"
                role="group"
                aria-label={`${row.name} risk level ${row.riskLabel}`}
              >
                {["low", "moderate", "high"].map((level) => {
                  const selected = row.risk === level;
                  const label = level === "low"
                    ? "Low"
                    : level === "moderate"
                      ? "Moderate"
                      : "High";
                  return (
                    <span
                      key={level}
                      className={
                        `assist-feedback-risk-tick`
                        + (selected ? " assist-feedback-risk-tick--selected" : "")
                      }
                      aria-current={selected ? "true" : undefined}
                    >
                      <span className="assist-feedback-risk-tick-mark" aria-hidden="true">
                        {selected ? "●" : "○"}
                      </span>
                      {label}
                    </span>
                  );
                })}
              </div>
            </header>

            <p className="assist-feedback-harm-intro">{row.harmIntro}</p>
            <ul className="assist-feedback-harm-list">
              {row.harms.map((harm) => (
                <li key={harm}>{harm}</li>
              ))}
            </ul>
          </article>
        ))}
      </div>

      <section className="assist-feedback-concern" aria-label="Next steps">
        <h5>{report.concernPrompt}</h5>
        <p>{report.nextStep}</p>
      </section>

      {report.resources?.length ? (
        <section className="assist-feedback-resources" aria-label="Helpful links">
          <h5>Helpful links</h5>
          <ul>
            {report.resources.map((resource) => (
              <li key={`${resource.url}-${resource.label}`}>
                <a
                  href={resource.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {resource.label} ↗
                </a>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {report.disclaimer ? (
        <p className="muted assist-feedback-disclaimer">{report.disclaimer}</p>
      ) : null}
    </div>
  );
}
