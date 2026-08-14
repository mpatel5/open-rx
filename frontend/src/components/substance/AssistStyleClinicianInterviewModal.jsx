import { useMemo, useState } from "react";
import AssistStyleFeedbackReport from "./AssistStyleFeedbackReport.jsx";
import {
  ASSIST_STYLE_INTRO,
  ASSIST_STYLE_SUBSTANCES,
  buildAssistStyleClinicianFeedback,
  buildAssistStyleInterviewSteps,
  questionMetaForAssistStyleStep,
  shouldSkipAssistStyleStep,
} from "../../lib/assistStyleClinicianInterview.js";

const PRINT_BODY_CLASS = "print-assist-feedback";

function printReport() {
  document.body.classList.add(PRINT_BODY_CLASS);
  const cleanup = () => {
    document.body.classList.remove(PRINT_BODY_CLASS);
    window.removeEventListener("afterprint", cleanup);
  };
  window.addEventListener("afterprint", cleanup);
  window.setTimeout(cleanup, 2000);
  window.print();
}

function ResponseCard({ kind }) {
  if (kind === "frequency") {
    return (
      <aside className="assist-interview-response-card" aria-label="Response card">
        <p><strong>Response card</strong></p>
        <ul>
          <li><strong>Never:</strong> not used in the last 3 months</li>
          <li><strong>Once or twice:</strong> 1–2 times in the last 3 months</li>
          <li><strong>Monthly:</strong> 1–3 times in one month</li>
          <li><strong>Weekly:</strong> 1–4 times per week</li>
          <li><strong>Daily or almost daily:</strong> 5–7 days per week</li>
        </ul>
      </aside>
    );
  }
  if (kind === "recency") {
    return (
      <aside className="assist-interview-response-card" aria-label="Response card">
        <p><strong>Response card</strong></p>
        <ul>
          <li>No, never</li>
          <li>Yes, but not in the past 3 months</li>
          <li>Yes, in the past 3 months</li>
        </ul>
      </aside>
    );
  }
  return null;
}

/**
 * ASSIST-style clinician interviewer modal.
 */
export default function AssistStyleClinicianInterviewModal({
  open,
  onClose,
  onCompleted = null,
}) {
  const [stepIndex, setStepIndex] = useState(0);
  const [lifetimeUsed, setLifetimeUsed] = useState(() => new Set());
  const [answersBySubstance, setAnswersBySubstance] = useState({});
  const [injection, setInjection] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const steps = useMemo(
    () => buildAssistStyleInterviewSteps([...lifetimeUsed]),
    [lifetimeUsed],
  );

  if (!open) return null;

  function reset() {
    setStepIndex(0);
    setLifetimeUsed(new Set());
    setAnswersBySubstance({});
    setInjection(null);
    setFeedback(null);
  }

  function close() {
    reset();
    onClose?.();
  }

  function goNext(fromIndex = stepIndex) {
    let next = fromIndex + 1;
    while (
      next < steps.length
      && shouldSkipAssistStyleStep(steps[next], answersBySubstance)
    ) {
      next += 1;
    }
    if (next >= steps.length || steps[next]?.type === "result") {
      const report = buildAssistStyleClinicianFeedback({
        lifetimeUsedIds: [...lifetimeUsed],
        answersBySubstance,
        injection,
      });
      setFeedback(report);
      setStepIndex(steps.findIndex((step) => step.type === "result"));
      onCompleted?.(report);
      return;
    }
    setStepIndex(next);
  }

  function setSubstanceAnswer(substanceId, field, value) {
    setAnswersBySubstance((prev) => ({
      ...prev,
      [substanceId]: {
        ...(prev[substanceId] || {}),
        [field]: value,
      },
    }));
  }

  function toggleLifetime(id) {
    setLifetimeUsed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const step = feedback
    ? { type: "result", id: "result" }
    : (steps[stepIndex] || { type: "intro", id: "intro" });
  const meta = questionMetaForAssistStyleStep(step);

  return (
    <div className="screening-flow-overlay assist-interview-overlay">
      <div
        className="screening-flow screening-flow--modal medication-abuse-alert-dialog assist-interview-dialog"
        role="dialog"
        aria-modal="true"
        aria-label={ASSIST_STYLE_INTRO.title}
      >
        <header className="medication-abuse-alert-result-header no-print">
          <div>
            <h3>{ASSIST_STYLE_INTRO.title}</h3>
            <p className="muted">Interviewer-administered · OpenRX</p>
          </div>
          <button type="button" className="secondary-button" onClick={close}>
            Close
          </button>
        </header>

        {step.type === "intro" ? (
          <section className="assist-interview-step">
            <p className="assist-interview-script">{ASSIST_STYLE_INTRO.script}</p>
            <p className="muted">{ASSIST_STYLE_INTRO.note}</p>
            <div className="patient-screening-tool-actions">
              <button type="button" className="primary-button" onClick={() => goNext(0)}>
                Begin interview
              </button>
            </div>
          </section>
        ) : null}

        {step.type === "lifetime" ? (
          <section className="assist-interview-step">
            <h4>Lifetime use</h4>
            <p>
              In the patient’s life, which of the following substances have they ever used
              (non-medical use only)?
            </p>
            <div className="assist-interview-lifetime-grid" role="group" aria-label="Lifetime substances">
              {ASSIST_STYLE_SUBSTANCES.map((item) => {
                const checked = lifetimeUsed.has(item.id);
                return (
                  <label key={item.id} className="assist-interview-check">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleLifetime(item.id)}
                    />
                    <span>{item.name}</span>
                  </label>
                );
              })}
            </div>
            <div className="patient-screening-tool-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setStepIndex(0)}
              >
                Back
              </button>
              <button
                type="button"
                className="primary-button"
                onClick={() => {
                  if (!lifetimeUsed.size) {
                    const report = buildAssistStyleClinicianFeedback({
                      lifetimeUsedIds: [],
                      answersBySubstance: {},
                      injection: null,
                    });
                    setFeedback(report);
                    onCompleted?.(report);
                    return;
                  }
                  goNext(stepIndex);
                }}
              >
                Continue
              </button>
            </div>
          </section>
        ) : null}

        {["frequency", "urge", "problems", "roleFailure", "othersConcerned", "failedControl"]
          .includes(step.type) ? (
          <section className="assist-interview-step">
            <h4>{ASSIST_STYLE_SUBSTANCES.find((item) => item.id === step.substanceId)?.name}</h4>
            <p>{meta.prompt}</p>
            <ResponseCard kind={meta.responseCard} />
            <div className="assist-interview-options" role="group" aria-label="Interview response">
              {meta.options.map((option) => (
                <button
                  key={`${step.id}-${option.value}`}
                  type="button"
                  className="secondary-button assist-interview-option"
                  onClick={() => {
                    const field = step.type;
                    setSubstanceAnswer(step.substanceId, field, option.value);
                    // Use functional next with updated answers via immediate local merge
                    const nextAnswers = {
                      ...answersBySubstance,
                      [step.substanceId]: {
                        ...(answersBySubstance[step.substanceId] || {}),
                        [field]: option.value,
                      },
                    };
                    let next = stepIndex + 1;
                    while (
                      next < steps.length
                      && shouldSkipAssistStyleStep(steps[next], nextAnswers)
                    ) {
                      next += 1;
                    }
                    if (next >= steps.length || steps[next]?.type === "result") {
                      const report = buildAssistStyleClinicianFeedback({
                        lifetimeUsedIds: [...lifetimeUsed],
                        answersBySubstance: nextAnswers,
                        injection,
                      });
                      setFeedback(report);
                      onCompleted?.(report);
                      return;
                    }
                    // injection step may remain
                    if (steps[next]?.type === "injection") {
                      setAnswersBySubstance(nextAnswers);
                      setStepIndex(next);
                      return;
                    }
                    setAnswersBySubstance(nextAnswers);
                    setStepIndex(next);
                  }}
                >
                  <span>{option.label}</span>
                  {option.hint ? <span className="muted"> — {option.hint}</span> : null}
                </button>
              ))}
            </div>
            <div className="patient-screening-tool-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setStepIndex(Math.max(0, stepIndex - 1))}
              >
                Back
              </button>
            </div>
          </section>
        ) : null}

        {step.type === "injection" ? (
          <section className="assist-interview-step">
            <h4>Injection risk</h4>
            <p>Has the patient ever used any drug by injection?</p>
            <ResponseCard kind="recency" />
            <div className="assist-interview-options">
              {[
                { value: "never", label: "No, never" },
                { value: "not_recent", label: "Yes, but not in the past 3 months" },
                { value: "recent", label: "Yes, in the past 3 months" },
              ].map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="secondary-button assist-interview-option"
                  onClick={() => {
                    const nextInjection = option.value;
                    setInjection(nextInjection);
                    const report = buildAssistStyleClinicianFeedback({
                      lifetimeUsedIds: [...lifetimeUsed],
                      answersBySubstance,
                      injection: nextInjection,
                    });
                    setFeedback(report);
                    onCompleted?.(report);
                  }}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </section>
        ) : null}

        {feedback ? (
          <section className="assist-interview-result">
            <div className="assist-feedback-print-root">
              <AssistStyleFeedbackReport report={feedback} />
              {feedback.injection && feedback.injection !== "never" ? (
                <p className="assist-interview-injection-note" role="note">
                  Injection history flagged (
                  {feedback.injection === "recent" ? "past 3 months" : "lifetime, not recent"}
                  ). Consider infection-risk counseling and safer-use education.
                </p>
              ) : null}
            </div>
            <div className="assist-feedback-actions no-print">
              <div className="assist-feedback-actions-row">
                <button type="button" className="secondary-button" onClick={printReport}>
                  Print this report
                </button>
                <button type="button" className="secondary-button" onClick={reset}>
                  Restart interview
                </button>
                <button type="button" className="primary-button" onClick={close}>
                  Done
                </button>
              </div>
            </div>
          </section>
        ) : null}
      </div>
    </div>
  );
}
