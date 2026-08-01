import { useState } from "react";

export default function ClinicianSubstanceScreeningPanel({ report }) {
  const [expanded, setExpanded] = useState(false);
  const screeningResults = report?.screening_results || [];
  const screeningOptions = report?.screening_options || [];
  if (!screeningResults.length && !screeningOptions.length) return null;

  const panelTitle = screeningOptions[0]?.title || "Screening";
  return (
    <section className="clinician-substance-screening">
      <button
        type="button"
        className="uspstf-collapsible-toggle clinician-substance-screening-toggle"
        onClick={() => setExpanded((current) => !current)}
      >
        {panelTitle} {expanded ? "▾" : "▸"}
      </button>
      {expanded ? (
        <div className="clinician-substance-screening-panel">
          {screeningResults.map((entry) => (
            <article key={entry.session_id || entry.instrument_id} className="clinician-screening-result">
              <p><strong>Status:</strong> {entry.status || "completed"}</p>
              <p><strong>Completion date:</strong> {entry.completed_at || "—"}</p>
              <p><strong>Instrument version:</strong> {entry.instrument_version || "—"}</p>
              <p><strong>Source-defined substance-specific results:</strong> {entry.source_defined_results?.join?.(", ") || entry.interpretation?.label || "—"}</p>
              <p><strong>Clinical diagnosis:</strong> Not determined</p>
              <details>
                <summary>Responses</summary>
                <pre>{JSON.stringify(entry.responses || {}, null, 2)}</pre>
              </details>
              <details>
                <summary>Branching history</summary>
                <pre>{JSON.stringify(entry.branching_history || [], null, 2)}</pre>
              </details>
              <details>
                <summary>Score details</summary>
                <pre>{JSON.stringify(entry.score_details || {}, null, 2)}</pre>
              </details>
              <details>
                <summary>Interpretation</summary>
                <pre>{JSON.stringify(entry.interpretation || {}, null, 2)}</pre>
              </details>
              <details>
                <summary>Source provenance</summary>
                <pre>{JSON.stringify(entry.source_provenance || {}, null, 2)}</pre>
              </details>
            </article>
          ))}
          {!screeningResults.length ? (
            <p className="muted">No completed screening sessions for this review.</p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
