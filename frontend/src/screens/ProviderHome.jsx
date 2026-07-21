import { useEffect, useRef, useState } from "react";
import {
  analyzeDemo,
  analyzeManual,
  fetchDemoCases,
  streamAssistant,
} from "../api";
import FindingCards from "../components/FindingCards";
import ReviewIntakeFlow from "../components/ReviewIntakeFlow";
import { looksLikeCaseUpdate } from "../lib/conversation";
import { intakePayloadFromProfile, profileToExtracted } from "../lib/clinicianIntake";
import { enrichAnalysisWithIntake } from "../lib/patientReviewPresentation";

const QUICK_PROMPTS = [
  { id: "polypharmacy", label: "Demo: polypharmacy", kind: "demo", demoId: "polypharmacy" },
  { id: "data_quality", label: "Demo: data quality", kind: "demo", demoId: "data_quality" },
  { id: "manual", label: "Structured intake", kind: "manual" },
  { id: "upload", label: "Upload chart", kind: "upload" },
];

function ProviderHome({
  provider,
  recents,
  onOpenRecent,
  onOpenFullAnalysis,
  onDraftNote,
  onAnalyzed,
  onBack,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const [asking, setAsking] = useState(false);
  const [showIntake, setShowIntake] = useState(false);
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [pendingIngest, setPendingIngest] = useState(null);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const reviewFlowRef = useRef(null);

  useEffect(() => {
    fetchDemoCases().catch(() => {});
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, showIntake, error, running, asking]);

  useEffect(() => {
    if (!showIntake || !pendingIngest || !reviewFlowRef.current) return;
    let cancelled = false;
    async function run() {
      try {
        if (pendingIngest.type === "text") {
          await reviewFlowRef.current.ingestFreeText(pendingIngest.payload);
        } else if (pendingIngest.type === "file") {
          await reviewFlowRef.current.ingestChartFile(pendingIngest.payload);
        }
      } finally {
        if (!cancelled) setPendingIngest(null);
      }
    }
    run();
    return () => {
      cancelled = true;
    };
  }, [showIntake, pendingIngest]);

  function pushNotice(text) {
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-notice`, role: "system", text },
    ]);
  }

  function pushAnalysis(analysis, lead) {
    setLatestAnalysis(analysis);
    setMessages((prev) => {
      const withoutOldAnalysis = prev.filter((message) => !message.analysis);
      return [
        ...withoutOldAnalysis,
        {
          id: `${Date.now()}-analysis`,
          role: "system",
          text: lead,
          analysis,
        },
      ];
    });
    onAnalyzed?.(analysis);
  }

  async function runAnalysisFromProfile(profile) {
    const extracted = profileToExtracted(profile);
    if (!extracted.medications?.length || running) return;
    setError(null);
    setRunning(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      const enriched = enrichAnalysisWithIntake(analysis, profile);
      pushAnalysis(
        enriched,
        "Clinical engine complete. Findings below are engine-verified. Edit the intake above to re-run, or ask follow-up questions below."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function askAboutReview(question) {
    if (!latestAnalysis?.summary) return;
    setAsking(true);
    const answerId = `${Date.now()}-answer`;
    setMessages((prev) => [
      ...prev,
      { id: answerId, role: "system", text: "", streaming: true },
    ]);
    try {
      const full = await streamAssistant(
        {
          question,
          context: latestAnalysis.summary,
          audience: "clinician",
        },
        {
          onDelta: (_delta, soFar) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === answerId ? { ...m, text: soFar } : m))
            );
          },
        }
      );
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId
            ? {
                ...m,
                text: full || "No answer available from this review's findings.",
                streaming: false,
              }
            : m
        )
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId
            ? { ...m, text: err.message, streaming: false }
            : m
        )
      );
    } finally {
      setAsking(false);
    }
  }

  function openIntake({ pending = null } = {}) {
    setShowIntake(true);
    if (pending) setPendingIngest(pending);
  }

  async function handleComposerSubmit(event) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || running || asking) return;
    setError(null);
    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      if (!showIntake) {
        openIntake({ pending: { type: "text", payload: trimmed } });
        return;
      }
      await reviewFlowRef.current?.ingestFreeText(trimmed);
      return;
    }

    await askAboutReview(trimmed);
  }

  async function handleQuick(pill) {
    if (pill.kind === "manual") {
      openIntake();
      if (messages.length === 0) {
        pushNotice("Use the structured intake below to confirm medications, allergies, labs, and follow-ups before analysis.");
      }
      return;
    }
    if (pill.kind === "upload") {
      fileRef.current?.click();
      return;
    }
    if (pill.kind !== "demo") return;
    setError(null);
    setRunning(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Run demo case: ${pill.label}` },
    ]);
    try {
      const analysis = await analyzeDemo(pill.demoId);
      setShowIntake(false);
      pushAnalysis(
        analysis,
        "Demo analysis complete. Findings below are engine-verified — start structured intake or paste an updated case to re-run."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Uploaded chart: ${file.name}` },
    ]);
    openIntake({ pending: { type: "file", payload: file } });
  }

  const formIntakeActive = showIntake && !latestAnalysis;
  const busy = running || asking;
  const showComposer = !formIntakeActive;

  return (
    <div className="provider-shell">
      <aside className="provider-sidebar">
        <button className="link-button" onClick={onBack}>← Back</button>
        <div className="provider-identity">
          <p className="provider-identity-label">Provider</p>
          <p className="provider-identity-name">
            {provider?.name || "Verified clinician"}
          </p>
          {provider?.npi && <p className="muted">NPI {provider.npi}</p>}
        </div>

        <h3 className="sidebar-heading">History</h3>
        <div className="sidebar-history">
          {recents.length === 0 && <p className="muted">No recent reviews yet.</p>}
          {recents.map((entry) => (
            <button
              key={entry.id}
              className="sidebar-history-item"
              onClick={() => onOpenRecent(entry)}
              disabled={!entry.report}
            >
              <span>{entry.name}</span>
              <span className="muted">
                {entry.medCount ?? "—"} meds · {entry.risk || "—"}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <section className="provider-main">
        {messages.length === 0 && !showIntake && (
          <div className="provider-hero">
            <h2>What case are you reviewing?</h2>
            <p className="muted">
              Paste a chart snippet, upload a document, or open structured intake. Confirm medications and context before the clinical engine runs.
            </p>
            <div className="quick-pills quick-pills--hero">
              {QUICK_PROMPTS.map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  className="quick-pill"
                  disabled={busy}
                  onClick={() => handleQuick(pill)}
                >
                  {pill.label}
                </button>
              ))}
            </div>
          </div>
        )}
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
          hidden
          onChange={handleUpload}
        />

        <div className="conversation-thread">
          {messages.length === 0 && !showIntake && (
            <div className="conversation-empty">
              <p>
                Example: 78F with AF and T2DM on warfarin 5 mg daily, aspirin 81 mg,
                ibuprofen PRN, metformin 1000 mg BID. eGFR unknown.
              </p>
            </div>
          )}

          {messages.map((message) => (
            <div
              key={message.id}
              className={`thread-message thread-message--${message.role}`}
            >
              {message.text && <p>{message.text}{message.streaming ? "▍" : ""}</p>}
              {message.analysis && (
                <FindingCards
                  analysis={message.analysis}
                  onOpenFull={onOpenFullAnalysis}
                  onDraftNote={onDraftNote}
                />
              )}
            </div>
          ))}

          {showIntake && (
            <div className="provider-intake-anchor">
              <ReviewIntakeFlow
                ref={reviewFlowRef}
                audience="clinician"
                disabled={busy}
                hidden={running}
                reviewed={Boolean(latestAnalysis)}
                onNotice={pushNotice}
                onSubmit={(profile) => {
                  setLatestAnalysis(null);
                  void runAnalysisFromProfile(profile);
                }}
              />
            </div>
          )}

          {error && <div className="error-banner">{error}</div>}
          <div ref={bottomRef} />
        </div>

        {(messages.length > 0 || showIntake) && (
          <div className="quick-pills">
            {QUICK_PROMPTS.map((pill) => (
              <button
                key={pill.id}
                type="button"
                className="quick-pill"
                disabled={busy}
                onClick={() => handleQuick(pill)}
              >
                {pill.label}
              </button>
            ))}
          </div>
        )}

        {showComposer && (
          <form className="composer" onSubmit={handleComposerSubmit}>
            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleComposerSubmit(e);
                }
              }}
              placeholder={
                latestAnalysis
                  ? "Ask about findings, or paste an updated case…"
                  : showIntake
                    ? "Paste chart text to prefill the intake form…"
                    : "Describe the patient, meds, labs…"
              }
              disabled={busy}
            />
            <button className="primary-button" type="submit" disabled={busy || !input.trim()}>
              {running || asking ? "…" : "Send"}
            </button>
          </form>
        )}
      </section>
    </div>
  );
}

export default ProviderHome;
