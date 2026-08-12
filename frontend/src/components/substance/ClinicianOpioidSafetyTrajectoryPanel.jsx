import { useState } from "react";

function stateTone(state) {
  switch (state) {
    case "high_concern":
      return "ost-tone-high";
    case "increasing_risk":
      return "ost-tone-increasing";
    case "emerging_concern":
      return "ost-tone-emerging";
    case "stable":
      return "ost-tone-stable";
    default:
      return "ost-tone-insufficient";
  }
}

export default function ClinicianOpioidSafetyTrajectoryPanel({ report }) {
  const [expanded, setExpanded] = useState(false);
  const ost = report?.opioid_safety_trajectory;
  if (!ost?.assessment) return null;

  const assessment = ost.assessment;
  const display = ost.display || {};
  const history = ost.trajectory_history || [];
  const whatChanged = ost.what_changed || [];
  const factors = assessment.contributing_factors || [];
  const considerations = assessment.clinical_considerations || [];
  const painPanel = assessment.persistent_pain_panel || {};
  const features = assessment.features || {};
  const missing = assessment.missing || features.missing || [];
  const predictor = ost.predictor || {};

  return (
    <section className="clinician-opioid-safety-trajectory">
      <button
        type="button"
        className="uspstf-collapsible-toggle clinician-ost-toggle"
        onClick={() => setExpanded((current) => !current)}
      >
        Opioid Safety Trajectory {expanded ? "▾" : "▸"}
      </button>
      {expanded ? (
        <div className={`clinician-ost-panel ${stateTone(assessment.trajectory)}`}>
          <p className="clinician-ost-disclaimer muted">{display.disclaimer}</p>

          <div className="clinician-ost-summary">
            <p>
              <strong>Current state:</strong> {display.state_label || assessment.trajectory}
            </p>
            <p>
              <strong>Direction:</strong> {display.direction_label || assessment.direction}
            </p>
            <p>
              <strong>Data completeness:</strong> {assessment.data_completeness}
            </p>
          </div>

          {(() => {
            const persistence = ost.persistence || {};
            const insufficient =
              persistence.insufficient_longitudinal_history === true || history.length < 2;
            if (insufficient) {
              return (
                <div className="clinician-ost-timeline" aria-label="Trajectory history">
                  <h4>Trajectory History</h4>
                  <p className="muted">Insufficient longitudinal history</p>
                  {history.length === 1 ? (
                    <ol className="clinician-ost-timeline-list">
                      <li key={history[0].assessment_id || history[0].assessment_date}>
                        <span className="clinician-ost-timeline-date">
                          {history[0].assessment_date}
                        </span>
                        <span className={`clinician-ost-timeline-state ${stateTone(history[0].trajectory)}`}>
                          {String(history[0].trajectory || "")
                            .split("_")
                            .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
                            .join(" ")}
                        </span>
                      </li>
                    </ol>
                  ) : null}
                </div>
              );
            }
            return (
              <div className="clinician-ost-timeline" aria-label="Trajectory history visualization">
                <h4>Trajectory History</h4>
                <ol className="clinician-ost-timeline-list">
                  {history.map((entry) => (
                    <li key={entry.assessment_id || entry.assessment_date}>
                      <span className="clinician-ost-timeline-date">{entry.assessment_date}</span>
                      <span className={`clinician-ost-timeline-state ${stateTone(entry.trajectory)}`}>
                        {String(entry.trajectory || "")
                          .split("_")
                          .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
                          .join(" ")}
                      </span>
                    </li>
                  ))}
                </ol>
                {persistence.persisted_count ? (
                  <p className="muted">
                    Persisted assessments: {persistence.persisted_count}
                    {persistence.record_id ? ` · latest record ${persistence.record_id}` : ""}
                  </p>
                ) : null}
              </div>
            );
          })()}


          {whatChanged.length ? (
            <div>
              <h4>What Changed</h4>
              <ul>
                {whatChanged.map((item) => (
                  <li key={`${item.factor_id}-${item.change}`}>
                    {item.label} ({item.change}
                    {item.clinical_role === "observational_only" ? "; observational" : ""})
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {factors.length ? (
            <div>
              <h4>Contributing Factors</h4>
              <ul>
                {factors.map((factor) => (
                  <li key={factor.factor_id}>
                    <strong>{factor.label}</strong>
                    {factor.detail ? ` — ${factor.detail}` : ""}
                    {factor.medications?.length
                      ? ` Medications: ${factor.medications.join(", ")}.`
                      : ""}
                    {factor.clinical_role === "observational_only" ? (
                      <span className="muted"> (observational; does not escalate state alone)</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="muted">No contributing factors detected for this assessment.</p>
          )}

          <div>
            <h4>Pain and Function</h4>
            <p>
              Pain score (current / previous):{" "}
              {features.pain_score_current ?? "unknown"} /{" "}
              {features.pain_score_previous ?? "unknown"}
            </p>
            <p>
              Pain trend (descriptive): {features.pain_trend || "unavailable"}
            </p>
            <p>
              Functional status: {features.functional_status_current || "unknown"}
            </p>
            <p>
              Functional trend (descriptive): {features.functional_trend || "unavailable"}
            </p>
            <p>
              Functional goal: {features.functional_goal || "unknown"}
              {features.functional_goal_status
                ? ` (${String(features.functional_goal_status).replaceAll("_", " ")})`
                : ""}
            </p>
            <p>
              Treatment benefit:{" "}
              {features.treatment_benefit_status
                ? String(features.treatment_benefit_status).replaceAll("_", " ")
                : "unknown"}
            </p>
            <p>
              Opioid exposure direction (descriptive):{" "}
              {features.opioid_exposure_direction || "unavailable"}
            </p>
            {features.pain_function?.combined_pattern?.clinician_wording ? (
              <p>
                <strong>Combined pattern:</strong>{" "}
                {features.pain_function.combined_pattern.clinician_wording}
                <span className="muted"> (observational; does not escalate state alone)</span>
              </p>
            ) : null}
          </div>

          {painPanel.applicable ? (
            <div>
              <h4>{painPanel.title || "Persistent Pain / Further Evaluation"}</h4>
              {painPanel.summary ? <p className="muted">{painPanel.summary}</p> : null}
              {painPanel.sections
                ? Object.entries(painPanel.sections).map(([sectionKey, sectionValue]) => (
                    <div key={sectionKey} className="clinician-ost-pf-section">
                      <h5>{sectionKey.replaceAll("_", " ")}</h5>
                      <ul>
                        {Object.entries(sectionValue || {}).map(([key, value]) => (
                          <li key={key}>
                            <strong>{key.replaceAll("_", " ")}:</strong>{" "}
                            {value == null || value === ""
                              ? "unknown"
                              : Array.isArray(value)
                                ? value.length
                                  ? value.join(", ")
                                  : "none documented"
                                : typeof value === "object"
                                  ? JSON.stringify(value)
                                  : String(value)}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))
                : (
                  <ul>
                    {Object.entries(painPanel.fields || {}).map(([key, value]) => (
                      <li key={key}>
                        <strong>{key.replaceAll("_", " ")}:</strong>{" "}
                        {value == null || value === ""
                          ? "unknown"
                          : Array.isArray(value)
                            ? value.length
                              ? value.join(", ")
                              : "none documented"
                            : String(value)}
                      </li>
                    ))}
                  </ul>
                )}
            </div>
          ) : null}


          {considerations.length ? (
            <div>
              <h4>Clinical Considerations</h4>
              {considerations.map((block) => (
                <article key={block.category} className="clinician-ost-consideration">
                  <h5>{block.title}</h5>
                  <ul>
                    {(block.items || []).map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                  {block.note ? <p className="muted">{block.note}</p> : null}
                </article>
              ))}
            </div>
          ) : null}

          {missing.length ? (
            <div>
              <h4>Missing information</h4>
              <p className="muted">
                Uncertainty may reflect incomplete structured data. Missing fields are not treated
                as negative findings.
              </p>
              <ul>
                {missing.map((field) => (
                  <li key={field}>{field}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <details>
            <summary>Evidence / versions</summary>
            <p>Rule version: {assessment.rule_version}</p>
            <p>Evidence / snapshot version: {assessment.evidence_version || "not attached"}</p>
            <p>
              Predictive model: {predictor.status || "disabled"}
              {predictor.probability == null ? " (no probability)" : ""}
            </p>
            <p className="muted">
              Experimental predictors cannot change trajectory state or diagnose OUD.
            </p>
          </details>
        </div>
      ) : null}
    </section>
  );
}
