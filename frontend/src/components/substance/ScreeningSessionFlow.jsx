import { useEffect, useId, useRef, useState } from "react";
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
import { isTapsTextQuestion, tapsProgressMetaFromNext } from "../../lib/tapsIntake";
import { screeningSessionProgress } from "../../lib/screeningSessionProgress.js";
import FormProgressBar from "../FormProgressBar.jsx";

const DEFAULT_SEX_PRE_SCREEN = {
  title: "One detail before you begin",
  explanation:
    "This answer is needed only to select the appropriate alcohol screening question.",
  male_label: "Male",
  female_label: "Female",
  prefer_not_label: "Prefer not to say",
};

export default function ScreeningSessionFlow({
  instrumentId,
  guestSessionId,
  clinicianReviewId = null,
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
  const [sexGateResolved, setSexGateResolved] = useState(Boolean(resumeSessionId));
  const [demographicSex, setDemographicSex] = useState(null);
  const [textDraft, setTextDraft] = useState("");
  const [pendingCount, setPendingCount] = useState(0);
  const [visibleTotal, setVisibleTotal] = useState(0);
  const [progressFloor, setProgressFloor] = useState(0);
  const fullScreen = mode === "fullscreen" || usesFullScreenStepper();
  const sexPreScreen = presentation?.sexPreScreen || DEFAULT_SEX_PRE_SCREEN;
  const titleId = useId();
  const disclaimerId = useId();
  const errorId = useId();
  const dialogRef = useRef(null);
  const previouslyFocused = useRef(null);

  function applyNextMeta(next, answeredCount) {
    const meta = tapsProgressMetaFromNext(next, answeredCount);
    setPendingCount(meta.tapsPendingCount);
    setVisibleTotal((prev) => Math.max(prev, meta.tapsVisibleTotal));
  }

  useEffect(() => {
    previouslyFocused.current = document.activeElement;
    const node = dialogRef.current;
    if (node) {
      const focusable = node.querySelector(
        'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
      );
      (focusable || node).focus?.();
    }
    function onKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        handleDecline();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusables = [
        ...dialogRef.current.querySelectorAll(
          'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        ),
      ];
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      if (!sexGateResolved) return;
      setLoading(true);
      setError("");
      try {
        if (resumeSessionId && resumeOwnerToken) {
          const payload = await getScreeningSession({
            sessionId: resumeSessionId,
            ownerToken: resumeOwnerToken,
          });
          if (cancelled) return;
          const resumedResponses = payload.session?.responses || {};
          setSessionId(payload.session?.session_id || resumeSessionId);
          setOwnerToken(resumeOwnerToken);
          setResponses(resumedResponses);
          setItems(payload.next?.items || []);
          setConfirmSubmit(Boolean(payload.next?.complete));
          applyNextMeta(payload.next, Object.keys(resumedResponses).length);
          return;
        }

        const payload = await startScreeningSession({
          instrumentId,
          guestSessionId,
          clinicianReviewId,
          consentOrAcknowledgment: true,
          demographicSex: demographicSex || undefined,
        });
        if (cancelled) return;
        const nextSessionId = payload.session?.session_id;
        const nextOwnerToken = payload.owner_token;
        setSessionId(nextSessionId);
        setOwnerToken(nextOwnerToken);
        setItems(payload.next?.items || []);
        applyNextMeta(payload.next, 0);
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
  }, [
    instrumentId,
    guestSessionId,
    clinicianReviewId,
    resumeSessionId,
    resumeOwnerToken,
    presentation,
    sexGateResolved,
    demographicSex,
  ]);

  const currentItem = items[currentIndex] || null;
  const answeredCount = Object.keys(responses || {}).length;
  const progress = screeningSessionProgress({
    sexGateResolved,
    confirmSubmit,
    completed: Boolean(result),
    answeredCount,
    pendingCount,
    visibleTotal,
    progressFloor,
  });

  useEffect(() => {
    setProgressFloor((floor) => Math.max(floor, progress.percent));
  }, [progress.percent]);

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
      setTextDraft("");
      applyNextMeta(payload.next, Object.keys(mergedResponses).length);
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

  function chooseSex(value) {
    setDemographicSex(value);
    setSexGateResolved(true);
  }

  const officialUrl = presentation?.officialSourceUrl;
  const progressTitle = presentation?.title || "Optional screening";

  return (
    <div
      ref={dialogRef}
      className={containerClass}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={presentation?.disclaimer ? disclaimerId : undefined}
      tabIndex={-1}
    >
      <div className="screening-flow-progress">
        <FormProgressBar
          title={progressTitle}
          phaseLabel={`${progress.percent}%`}
          percent={progress.percent}
          detail={progress.detail}
          ariaLabel={`${progressTitle} progress ${progress.percent} percent`}
        />
      </div>

      <header className="screening-flow-header">
        <h3 id={titleId}>{presentation?.title || "Optional screening"}</h3>
        {presentation?.disclaimer ? (
          <p id={disclaimerId} className="muted">
            {presentation.disclaimer}
          </p>
        ) : null}
        <button
          type="button"
          className="secondary-button"
          onClick={handleDecline}
          aria-label={presentation?.declineLabel || "Not now"}
        >
          {presentation?.declineLabel || "Not now"}
        </button>
      </header>

      {loading ? <p className="muted" aria-live="polite">Loading…</p> : null}
      {error ? (
        <p id={errorId} className="error-text" role="alert" aria-live="assertive">
          {error}
        </p>
      ) : null}

      {!sexGateResolved ? (
        <section className="screening-flow-question" aria-labelledby={`${titleId}-sex`}>
          <h4 id={`${titleId}-sex`}>{sexPreScreen.title || DEFAULT_SEX_PRE_SCREEN.title}</h4>
          <p>{sexPreScreen.explanation || DEFAULT_SEX_PRE_SCREEN.explanation}</p>
          <div
            className="screening-flow-options"
            role="group"
            aria-label="Sex for alcohol screening question selection"
          >
            <button
              type="button"
              className="primary-button"
              aria-label={sexPreScreen.male_label || "Male"}
              onClick={() => chooseSex("male")}
            >
              {sexPreScreen.male_label || "Male"}
            </button>
            <button
              type="button"
              className="primary-button"
              aria-label={sexPreScreen.female_label || "Female"}
              onClick={() => chooseSex("female")}
            >
              {sexPreScreen.female_label || "Female"}
            </button>
            <button
              type="button"
              className="secondary-button"
              aria-label={sexPreScreen.prefer_not_label || "Prefer not to say"}
              onClick={() => chooseSex(null)}
            >
              {sexPreScreen.prefer_not_label || "Prefer not to say"}
            </button>
          </div>
        </section>
      ) : null}

      {sexGateResolved && !result && !confirmSubmit && currentItem ? (
        <section className="screening-flow-question" aria-labelledby={`${titleId}-prompt`}>
          <p id={`${titleId}-prompt`} className="screening-flow-prompt">
            {currentItem.prompt}
          </p>
          {isTapsTextQuestion(currentItem) ? (
            <form
              className="screening-flow-text"
              onSubmit={(event) => {
                event.preventDefault();
                void handleAnswer(textDraft.trim());
              }}
            >
              <label>
                <span className="muted">
                  {currentItem.presentation?.comments_label || "Comments:"}
                </span>
                <input
                  type="text"
                  value={textDraft}
                  disabled={loading}
                  aria-label={currentItem.prompt}
                  placeholder="Type the drug name(s), or leave blank"
                  onChange={(event) => setTextDraft(event.target.value)}
                />
              </label>
              <div className="screening-flow-options" role="group" aria-label="Answer actions">
                <button type="submit" className="primary-button" disabled={loading}>
                  Continue
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={loading}
                  onClick={() => void handleAnswer("")}
                >
                  Skip question
                </button>
              </div>
            </form>
          ) : (
            <div
              className="screening-flow-options"
              role="group"
              aria-label="Answer options"
            >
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
          )}
          {fullScreen ? (
            <p className="muted screening-flow-step" aria-live="polite">
              Question {currentIndex + 1} of {items.length}
            </p>
          ) : null}
        </section>
      ) : null}

      {sexGateResolved && !result && confirmSubmit ? (
        <section className="screening-flow-confirm">
          <p>Review your answers before submitting. You can still go back and close without submitting.</p>
          <div className="screening-flow-actions">
            <button
              type="button"
              className="primary-button"
              disabled={loading}
              onClick={handleSubmitFinal}
              aria-label="Submit screening"
            >
              Submit screening
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={handleDecline}
              aria-label="Exit without submitting"
            >
              Exit without submitting
            </button>
          </div>
        </section>
      ) : null}

      {result ? (
        <section className="screening-flow-result" aria-live="polite">
          <h4>{result.patient_title || "Screening completed"}</h4>
          {result.source_defined_result ? <p>{result.source_defined_result}</p> : null}
          {result.recommended_next_step ? <p className="muted">{result.recommended_next_step}</p> : null}
          <p className="muted">{result.disclaimer || "This screening is not a diagnosis."}</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => onCompleted?.({ screening_result: result })}
          >
            Return to safety section
          </button>
        </section>
      ) : null}

      {officialUrl ? (
        <footer className="screening-flow-footer">
          <a
            href={officialUrl}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={
              presentation?.officialSourceLabel || "View official source (opens in new tab)"
            }
          >
            {presentation?.officialSourceLabel || "View official source (opens in new tab)"} ↗
          </a>
        </footer>
      ) : null}
    </div>
  );
}
