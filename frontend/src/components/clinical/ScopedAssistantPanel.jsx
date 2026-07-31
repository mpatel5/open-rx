import { useEffect, useRef, useState } from "react";
import { streamAssistant } from "../../api";

export default function ScopedAssistantPanel({
  scope,
  report,
  assistantContext,
  onClose,
}) {
  const [followUp, setFollowUp] = useState("");
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const abortRef = useRef(null);
  const panelRef = useRef(null);

  const available = report?.llm_available !== false;

  useEffect(() => {
    panelRef.current?.focus();
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    if (!scope?.prompt || !assistantContext) return undefined;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setAnswer("");
    setError(null);
    setLoading(true);

    streamAssistant(
      {
        question: scope.prompt,
        context: assistantContext,
        audience: "clinician",
      },
      {
        signal: controller.signal,
        onDelta: (_delta, soFar) => setAnswer(soFar),
      }
    )
      .then((full) => {
        if (!controller.signal.aborted) {
          setAnswer(full || "No answer available from this review's findings.");
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err.message || "Assistant request failed.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [scope?.id, scope?.prompt, assistantContext]);

  async function handleFollowUp(event) {
    event.preventDefault();
    const question = followUp.trim();
    if (!question || loading || !available) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setFollowUp("");
    setLoading(true);
    setError(null);

    const scopedQuestion = [
      scope?.label ? `Context: ${scope.label}` : null,
      scope?.prompt,
      `Follow-up: ${question}`,
    ].filter(Boolean).join("\n\n");

    try {
      const full = await streamAssistant(
        {
          question: scopedQuestion,
          context: assistantContext,
          audience: "clinician",
        },
        {
          signal: controller.signal,
          onDelta: (_delta, soFar) => setAnswer(soFar),
        }
      );
      if (!controller.signal.aborted) {
        setAnswer(full || "No answer available from this review's findings.");
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err.message || "Assistant request failed.");
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  if (!scope) return null;

  return (
    <section
      ref={panelRef}
      className="cmc-assistant-panel"
      role="region"
      aria-label={`OpenRx assistant: ${scope.label}`}
      tabIndex={-1}
    >
      <header className="cmc-assistant-header">
        <div>
          <p className="cmc-assistant-kicker">OpenRx assistant</p>
          <h2 className="cmc-assistant-title">{scope.label}</h2>
        </div>
        {onClose && (
          <button type="button" className="secondary-button" onClick={onClose}>
            Close
          </button>
        )}
      </header>

      {!available && (
        <p className="muted">
          Assistant is offline (no LLM configured). Findings above remain complete without it.
        </p>
      )}

      <div className="cmc-assistant-answer" aria-live="polite" aria-busy={loading}>
        {error ? <p className="error-banner">{error}</p> : null}
        {answer ? <p>{answer}</p> : null}
        {loading && !answer ? <p className="muted">Analyzing this patient's review…</p> : null}
        {loading && answer ? <p className="muted">Still writing…</p> : null}
      </div>

      <form className="cmc-assistant-followup" onSubmit={handleFollowUp}>
        <label className="cmc-assistant-followup-label" htmlFor="cmc-assistant-followup">
          Follow-up question
        </label>
        <div className="cmc-assistant-followup-row">
          <input
            id="cmc-assistant-followup"
            value={followUp}
            onChange={(event) => setFollowUp(event.target.value)}
            placeholder="Ask a follow-up about this scope…"
            disabled={!available || loading}
            maxLength={500}
          />
          <button type="submit" disabled={!available || loading || !followUp.trim()}>
            Ask
          </button>
        </div>
      </form>
    </section>
  );
}
