import { useEffect, useRef, useState } from "react";
import { analyzeDemo, analyzeManual, extractCase, fetchDemoCases } from "../api";
import ConfirmChips from "../components/ConfirmChips";
import PatientFindingCards from "../components/PatientFindingCards";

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
  const [pendingExtract, setPendingExtract] = useState(null);
  const [error, setError] = useState(null);
  const [demoReady, setDemoReady] = useState(false);
  const bottomRef = useRef(null);

  useEffect(() => {
    fetchDemoCases()
      .then(() => setDemoReady(true))
      .catch(() => setDemoReady(false));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingExtract, error, running]);

  async function submitText(text) {
    const trimmed = (text || "").trim();
    if (!trimmed || extracting || running) return;
    setError(null);
    setPendingExtract(null);
    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");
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
      const analysis = await analyzeManual({
        medications: extracted.medications,
        name: extracted.name || null,
        age: extracted.age ?? null,
        sex: extracted.sex || null,
        pregnant: extracted.pregnant ?? null,
        breastfeeding: extracted.breastfeeding ?? null,
        conditions: extracted.conditions || [],
        allergies: extracted.allergies || [],
        allergies_reviewed: Boolean((extracted.allergies || []).length),
        labs: extracted.labs || {},
        weight_kg: extracted.weight_kg ?? null,
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-analysis`,
          role: "system",
          text: "Here’s what stood out. Talk through these with your doctor or pharmacist.",
          analysis,
        },
      ]);
      onAnalyzed?.(analysis);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function runDemo() {
    setExtracting(true);
    setError(null);
    try {
      const analysis = await analyzeDemo("polypharmacy");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: "Show me the demo patient example." },
        {
          id: `${Date.now()}-analysis`,
          role: "system",
          text: "Demo example — for learning only. Talk with your own clinician about your medicines.",
          analysis,
        },
      ]);
      onAnalyzed?.(analysis);
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  return (
    <div className="patient-shell">
      <button className="link-button" onClick={onBack}>← Roles</button>
      <h2>Your medicines</h2>
      <p className="muted">
        OpenRx helps you prepare questions for your clinician. It does not tell you to start,
        stop, or change a dose.
      </p>

      <div className="quick-pills">
        <button
          type="button"
          className="quick-pill"
          disabled={!demoReady || extracting || running}
          onClick={runDemo}
        >
          Try a demo example
        </button>
        <button type="button" className="quick-pill quick-pill--locked" disabled title="Coming soon">
          Photo of bottles <span className="lock-mark">Locked</span>
        </button>
      </div>

      <div className="conversation-thread">
        {messages.map((message) => (
          <div key={message.id} className={`thread-message thread-message--${message.role}`}>
            <p>{message.text}</p>
            {message.analysis && <PatientFindingCards analysis={message.analysis} />}
          </div>
        ))}

        {pendingExtract && (
          <ConfirmChips
            extracted={pendingExtract}
            confirming={running}
            disabled={extracting || running}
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
          rows={3}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Example: I’m Maria, 68. I take metformin 1000 mg twice a day and lisinopril 20 mg daily…"
          disabled={extracting || running}
        />
        <button className="primary-button" type="submit" disabled={extracting || running || !input.trim()}>
          {extracting ? "Reading…" : "Continue"}
        </button>
      </form>
    </div>
  );
}

export default PatientHome;
