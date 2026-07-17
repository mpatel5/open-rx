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
import PatientFindingCards from "../components/PatientFindingCards";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";

function PatientHome({ onBack, onAnalyzed }) {
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "system",
      text:
        "Tell me your name and date of birth (or age), then list the medicines you take — "
        + "from bottle labels is perfect. I’ll show what I understood before anything runs.",
    },
  ]);
  const [input, setInput] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [running, setRunning] = useState(false);
  const [asking, setAsking] = useState(false);
  const [pendingExtract, setPendingExtract] = useState(null);
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [demoReady, setDemoReady] = useState(false);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => {
    fetchDemoCases()
      .then(() => setDemoReady(true))
      .catch(() => setDemoReady(false));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingExtract, error, running, asking]);

  function pushAnalysis(analysis, lead) {
    setLatestAnalysis(analysis);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-analysis`, role: "system", text: lead, analysis },
    ]);
    onAnalyzed?.(analysis);
  }

  async function extractFromText(trimmed) {
    setPendingExtract(null);
    setExtracting(true);
    try {
      const response = await extractCase(trimmed);
      setPendingExtract(response.extracted);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-system`,
          role: "system",
          text: "Please confirm this looks right before we check your medicines.",
        },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  async function runConfirmed(extracted) {
    if (!extracted?.medications?.length || running) return;
    setRunning(true);
    setPendingExtract(null);
    setError(null);
    try {
      const analysis = await analyzeManual(intakeFromExtracted(extracted));
      pushAnalysis(
        analysis,
        "Here’s what stood out. Ask a question about these notes, or update your medicine list to re-check. Talk with your doctor before changing anything."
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
    setMessages((prev) => [...prev, { id: answerId, role: "system", text: "", streaming: true }]);
    try {
      const full = await streamAssistant(
        {
          question,
          context: latestAnalysis.summary,
          audience: "patient",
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
                text:
                  full
                  || "I can only talk about what’s in this review. Ask your doctor or pharmacist for anything else.",
                streaming: false,
              }
            : m
        )
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId ? { ...m, text: err.message, streaming: false } : m
        )
      );
    } finally {
      setAsking(false);
    }
  }

  async function submitText(text) {
    const trimmed = (text || "").trim();
    if (!trimmed || extracting || running || asking) return;
    setError(null);
    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      await extractFromText(trimmed);
      return;
    }
    await askAboutReview(trimmed);
  }

  async function runDemo() {
    setExtracting(true);
    setError(null);
    try {
      const analysis = await analyzeDemo("polypharmacy");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: "Show me the demo patient example." },
      ]);
      pushAnalysis(
        analysis,
        "Demo example — for learning only. Talk with your own clinician about your medicines."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  async function handlePhoto(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setExtracting(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Shared a photo/file: ${file.name}` },
    ]);
    try {
      const analysis = await analyzeFile(file);
      pushAnalysis(
        analysis,
        "We checked what we could read from your file. Review the notes with your doctor or pharmacist — don’t change doses on your own."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  const busy = extracting || running || asking;

  return (
    <div className="patient-shell">
      <button className="link-button" onClick={onBack}>← Back</button>
      {messages.length <= 1 && (
        <>
          <h2>Let&apos;s build your medication profile together.</h2>
          <p className="muted">
            After you&apos;ve confirmed the information you&apos;ve shared, OpenRx will review your
            medications for safety, interactions, dosing, and opportunities to optimize therapy to
            help you prepare for conversations with your healthcare team.
          </p>
          <div className="quick-pills">
            <button
              type="button"
              className="quick-pill"
              disabled={!demoReady || busy}
              onClick={runDemo}
            >
              Try a demo
            </button>
            <button
              type="button"
              className="quick-pill"
              disabled={busy}
              onClick={() => fileRef.current?.click()}
            >
              Upload a photo
            </button>
          </div>
        </>
      )}
      <input
        ref={fileRef}
        type="file"
        accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
        hidden
        onChange={handlePhoto}
      />

      <div className="conversation-thread">
        {messages.map((message) => (
          <div key={message.id} className={`thread-message thread-message--${message.role}`}>
            {message.text && <p>{message.text}{message.streaming ? "▍" : ""}</p>}
            {message.analysis && <PatientFindingCards analysis={message.analysis} />}
          </div>
        ))}

        {pendingExtract && (
          <ConfirmChips
            extracted={pendingExtract}
            confirming={running}
            disabled={busy}
            onEdit={() => setPendingExtract(null)}
            onConfirm={() => runConfirmed(pendingExtract)}
          />
        )}

        {error && <div className="error-banner">{error}</div>}
        <div ref={bottomRef} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          submitText(input);
        }}
      >
        <textarea
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submitText(input);
            }
          }}
          placeholder={
            latestAnalysis
              ? "Ask a follow-up, or update your medicines…"
              : "Name, age, and medicines you take…"
          }
          disabled={busy}
        />
        <button className="primary-button" type="submit" disabled={busy || !input.trim()}>
          {extracting ? "…" : running ? "…" : asking ? "…" : "Send"}
        </button>
      </form>
    </div>
  );
}

export default PatientHome;
