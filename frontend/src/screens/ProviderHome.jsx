import { useEffect, useRef, useState } from "react";
import {
  analyzeDemo,
  analyzeFile,
  analyzeManual,
  extractCase,
  fetchDemoCases,
  streamAssistant,
} from "../api";
import ConfirmChips from "../components/ConfirmChips";
import FindingCards from "../components/FindingCards";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";

const QUICK_PROMPTS = [
  { id: "polypharmacy", label: "Demo: polypharmacy", kind: "demo", demoId: "polypharmacy" },
  { id: "data_quality", label: "Demo: data quality", kind: "demo", demoId: "data_quality" },
  { id: "manual", label: "Manual entry", kind: "manual" },
  { id: "upload", label: "Upload chart", kind: "upload" },
];

function ProviderHome({
  provider,
  recents,
  onOpenRecent,
  onOpenFullAnalysis,
  onDraftNote,
  onManualEntry,
  onAnalyzed,
  onBack,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [running, setRunning] = useState(false);
  const [asking, setAsking] = useState(false);
  const [pendingExtract, setPendingExtract] = useState(null);
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    fetchDemoCases().catch(() => {});
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingExtract, error, running, asking]);

  function pushAnalysis(analysis, lead) {
    setLatestAnalysis(analysis);
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-analysis`,
        role: "system",
        text: lead,
        analysis,
      },
    ]);
    onAnalyzed?.(analysis);
  }

  async function runConfirmedExtract(extracted) {
    if (!extracted?.medications?.length || running) return;
    setError(null);
    setRunning(true);
    setPendingExtract(null);
    try {
      const analysis = await analyzeManual(intakeFromExtracted(extracted));
      pushAnalysis(
        analysis,
        "Clinical engine complete. Findings below are engine-verified — not LLM guesses. Follow-ups that change the case re-run the engine; questions stay grounded in these findings."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function extractFromText(trimmed) {
    setPendingExtract(null);
    setExtracting(true);
    try {
      const response = await extractCase(trimmed);
      const extracted = response.extracted;
      setPendingExtract(extracted);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-system`,
          role: "system",
          text:
            extracted.extraction_method === "llm"
              ? "I extracted these fields from your note. Confirm before the clinical engine runs."
              : "I drafted these fields from your note (heuristic extract). Confirm before the clinical engine runs.",
        },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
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
                text: full || "No answer available from this review’s findings.",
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

  async function handleComposerSubmit(event) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || extracting || running || asking) return;
    setError(null);
    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    // No review yet, or follow-up that changes the case → extract → confirm → engine.
    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      await extractFromText(trimmed);
      return;
    }
    // Otherwise answer from the current engine review only (never invent findings).
    await askAboutReview(trimmed);
  }

  async function handleQuick(pill) {
    if (pill.kind === "manual") {
      onManualEntry?.();
      return;
    }
    if (pill.kind === "upload") {
      fileRef.current?.click();
      return;
    }
    if (pill.kind !== "demo") return;
    setError(null);
    setExtracting(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Run demo case: ${pill.label}` },
    ]);
    try {
      const analysis = await analyzeDemo(pill.demoId);
      pushAnalysis(
        analysis,
        "Demo analysis complete. Findings below are engine-verified — ask follow-ups about this review, or amend the case to re-run the engine."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setExtracting(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Uploaded chart: ${file.name}` },
    ]);
    try {
      const analysis = await analyzeFile(file);
      pushAnalysis(
        analysis,
        "Chart upload analyzed by the clinical engine. Confirm follow-up questions stay within these findings, or paste an updated case to re-run."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  const busy = extracting || running || asking;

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
        {messages.length === 0 && (
          <div className="provider-hero">
            <h2>What case are you reviewing?</h2>
            <p className="muted">
              Describe the patient in plain language. Confirm fields, then the clinical engine runs.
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
          {messages.length === 0 && (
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

          {pendingExtract && (
            <ConfirmChips
              extracted={pendingExtract}
              confirming={running}
              disabled={busy}
              onEdit={() => setPendingExtract(null)}
              onConfirm={() => runConfirmedExtract(pendingExtract)}
            />
          )}

          {error && <div className="error-banner">{error}</div>}
          <div ref={bottomRef} />
        </div>

        {messages.length > 0 && (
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
                ? "Ask about findings, or update the case…"
                : "Describe the patient, meds, labs…"
            }
            disabled={busy}
          />
          <button className="primary-button" type="submit" disabled={busy || !input.trim()}>
            {extracting || running || asking ? "…" : "Send"}
          </button>
        </form>
      </section>
    </div>
  );
}

export default ProviderHome;
