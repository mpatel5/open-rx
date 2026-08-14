import NidaResultCard from "./NidaResultCard.jsx";

const PRINT_BODY_CLASS = "print-taps-clinician-report";

function printTapsClinicianReport() {
  document.body.classList.add(PRINT_BODY_CLASS);
  const cleanup = () => {
    document.body.classList.remove(PRINT_BODY_CLASS);
    window.removeEventListener("afterprint", cleanup);
  };
  window.addEventListener("afterprint", cleanup);
  window.setTimeout(cleanup, 2000);
  window.print();
}

/**
 * Printable clinician TAPS report (NIDA taps-summary cards + score table).
 */
export default function TapsClinicianReport({ report }) {
  if (!report) return null;

  return (
    <div className="taps-clinician-report" aria-label={report.title}>
      <div className="taps-clinician-report-print-root">
        <header className="taps-clinician-report-header">
          <div>
            <h4 className="taps-clinician-report-title">{report.title}</h4>
            {report.subtitle ? <p className="muted">{report.subtitle}</p> : null}
            <p className="muted">
              Status: {report.status || "completed"}
              {report.completedAt ? ` · ${report.completedAt}` : ""}
              {report.instrumentVersion ? ` · ${report.instrumentVersion}` : ""}
            </p>
          </div>
          <button
            type="button"
            className="secondary-button no-print"
            onClick={printTapsClinicianReport}
          >
            Print TAPS report
          </button>
        </header>

        {report.substances?.length ? (
          <section aria-labelledby="taps-clinician-score-table-title">
            <h5 id="taps-clinician-score-table-title">{report.scoreTableTitle}</h5>
            <table className="assist-feedback-score-table taps-clinician-score-table">
              <thead>
                <tr>
                  <th scope="col">Substance</th>
                  <th scope="col">Score</th>
                  <th scope="col">NIDA risk level</th>
                </tr>
              </thead>
              <tbody>
                {report.substances.map((row) => (
                  <tr key={row.id}>
                    <td>{row.name}</td>
                    <td>{row.score == null || Number.isNaN(Number(row.score)) ? "—" : row.score}</td>
                    <td>
                      <span className={`assist-feedback-risk-pill assist-feedback-risk-pill--${row.risk === "minimal" ? "low" : row.risk}`}>
                        {row.riskLabel}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ) : null}

        {report.cards?.length ? (
          <div className="taps-nida-result-list" aria-label="NIDA TAPS clinician guidance">
            {report.cards.map((card) => (
              <NidaResultCard key={card.id} card={card} />
            ))}
          </div>
        ) : null}

        <p><strong>Diagnosis:</strong> {report.diagnosis}</p>
        <p className="muted">{report.disclaimer}</p>
        <p className="muted">{report.attribution}</p>

        {report.resources?.length ? (
          <ul className="taps-clinician-report-resources no-print">
            {report.resources.map((resource) => (
              <li key={`${resource.url}-${resource.label}`}>
                <a href={resource.url} target="_blank" rel="noopener noreferrer">
                  {resource.label} ↗
                </a>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
