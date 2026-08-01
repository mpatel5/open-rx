import { useEffect, useState } from "react";
import {
  completeScreeningSession,
  declineScreeningSession,
  getScreeningSession,
  startScreeningSession,
  submitScreeningResponse,
} from "../../api";
import {
  saveScreeningSessionAccess,
  usesFullScreenStepper,
} from "../../lib/substanceScreening";

export default function ScreeningSessionFlow({
  instrumentId,
  guestSessionId,
  presentation,
  mode = "modal",
  sessionId: resumeSessionId = null,
  ownerToken: resumeOwnerToken = null,
  onClose,
  onCompleted,
}) {
  const [sessionId, setSessionId] = useState(resumeSessionId);
  const [ownerToken, setOwnerToken] = useState(resumeOwnerToken);
  const [items, setItems] = useState([]);
  const [responses, setResponses] = useState({});
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const [result, setResult] = useState(null);
  const fullScreen = mode === "fullscreen" || usesFullScreenStepper();

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      setLoading(true);
      setError("");
      try {
        if (resumeSessionId && resumeOwnerToken) {
          const payload = await getScreeningSession({
            sessionId: resumeSessionId,
            ownerToken: resumeOwnerToken,
          });
          if (cancelled) return;
          setSessionId(payload.session?.session_id || resumeSessionId);
          setOwnerToken(resumeOwnerToken);
          setResponses(payload.session?.responses || {});
          setItems(payload.next?.items || []);
          setConfirmSubmit(Boolean(payload.next?.complete));
          return;
        }

        const payload = await startScreeningSession({
          instrumentId,
          guestSessionId,
          consentOrAcknowledgment: true,
        });
        if (cancelled) return;
        const nextSessionId = payload.session?.session_id;
        const nextOwnerToken = payload.owner_token;
        setSessionId(nextSessionId);
        setOwnerToken(nextOwnerToken);
        setItems(payload.next?.items || []);
        if (nextSessionId && nextOwnerToken) {
          saveScreeningSessionAccess(nextSessionId, {
            ownerToken: nextOwnerToken,
            instrumentId,
            presentation,
          });
        }
      } catch (err) {
        if (!cancelled) setError(err.message || "Screening is unavailable.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    boot();
    return () => {
      cancelled = true;
    };
  }, [instrumentId, guestSessionId, resumeSessionId, resumeOwnerToken, presentation]);

  const currentItem = items[currentIndex] || null;

  const containerClass = fullScreen
    ? "screening-flow screening-flow--fullscreen"
    : "screening-flow screening-flow--modal";

  async function handleAnswer(value) {
    if (!sessionId || !ownerToken || !currentItem) return;
    setLoading(true);
    setError("");
    try {
      const payload = await submitScreeningResponse({
        sessionId,
        ownerToken,
        questionId: currentItem.question_id,
        response: value,
      });
      const nextItems = payload.next?.items || [];
      const mergedResponses = {
        ...responses,
        [currentItem.question_id]: value,
      };
      setResponses(mergedResponses);
      if (payload.next?.complete) {
        setItems([]);
        setConfirmSubmit(true);
      } else if (nextItems.length) {
        setItems(nextItems);
        setCurrentIndex(0);
      } else {
        setConfirmSubmit(true);
      }
    } catch (err) {
      setError(err.message || "Could not save your answer.");
    } finally {
      setLoading(false);
    }
  }

  async function handleSubmitFinal() {
    if (!sessionId || !ownerToken) return;
    setLoading(true);
    setError("");
    try {
      const payload = await completeScreeningSession({
        sessionId,
        ownerToken,
        finalConfirmation: true,
      });
      setResult(payload.screening_result || null);
      onCompleted?.(payload);
    } catch (err) {
      setError(err.message || "Could not complete screening.");
    } finally {
      setLoading(false);
    }
  }

  async function handleDecline() {
    if (sessionId && ownerToken) {
      try {
        await declineScreeningSession({ sessionId, ownerToken });
      } catch {
        // Decline is best-effort; still close without shaming the patient.
      }
    }
    onClose?.();
  }

  const officialUrl = presentation?.officialSourceUrl;

  return (
    <div className={containerClass} role="dialog" aria-modal="true">
      <header className="screening-flow-header">
        <h3>{presentation?.title || "Optional screening"}</h3>
        {presentation?.disclaimer ? <p className="muted">{presentation.disclaimer}</p> : null}
        <button type="button" className="secondary-button" onClick={handleDecline}>
          {presentation?.declineLabel || "Not now"}
        </button>
      </header>

      {loading ? <p className="muted">Loading…</p> : null}
      {error ? <p className="error-text">{error}</p> : null}

      {!result && !confirmSubmit && currentItem ? (
        <section className="screening-flow-question">
          <p className="screening-flow-prompt">{currentItem.prompt}</p>
          <div className="screening-flow-options">
            {(currentItem.answer_options || []).map((option) => (
              <button
                key={option.value}
                type="button"
                className="primary-button"
                disabled={loading}
                onClick={() => handleAnswer(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
          {fullScreen ? (
            <p className="muted screening-flow-step">
              Question {currentIndex + 1} of {items.length}
            </p>
          ) : null}
        </section>
      ) : null}

      {!result && confirmSubmit ? (
        <section className="screening-flow-confirm">
          <p>Review your answers before submitting. You can still go back and close without submitting.</p>
          <div className="screening-flow-actions">
            <button type="button" className="primary-button" disabled={loading} onClick={handleSubmitFinal}>
              Submit screening
            </button>
            <button type="button" className="secondary-button" onClick={handleDecline}>
              Exit without submitting
            </button>
          </div>
        </section>
      ) : null}

      {result ? (
        <section className="screening-flow-result">
          <h4>{result.patient_title || "Screening completed"}</h4>
          {result.source_defined_result ? <p>{result.source_defined_result}</p> : null}
          {result.recommended_next_step ? <p className="muted">{result.recommended_next_step}</p> : null}
          <p className="muted">{result.disclaimer || "This screening is not a diagnosis."}</p>
          <button type="button" className="primary-button" onClick={() => onCompleted?.({ screening_result: result })}>
            Return to safety section
          </button>
        </section>
      ) : null}

      {officialUrl ? (
        <footer className="screening-flow-footer">
          <a href={officialUrl} target="_blank" rel="noopener noreferrer">
            {presentation?.officialSourceLabel || "View official source (opens in new tab)"} ↗
          </a>
        </footer>
      ) : null}
    </div>
  );
}
