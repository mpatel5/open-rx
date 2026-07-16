import { useEffect, useRef, useState } from "react";
import { extractCase, fetchDemoCases, analyzeDemo, analyzeManual } from "../api";
import ConfirmChips from "../components/ConfirmChips";
import FindingCards from "../components/FindingCards";

const QUICK_PROMPTS = [
  {
    id: "polypharmacy",
    label: "Demo: polypharmacy",
    kind: "demo",
    demoId: "polypharmacy",
  },
  {
    id: "data_quality",
    label: "Demo: data quality",
    kind: "demo",
    demoId: "data_quality",
  },
  {
    id: "manual",
    label: "Manual entry",
    kind: "locked",
    title: "Coming soon — use chat or a demo case for now",
  },
  {
    id: "upload",
    label: "Upload chart",
    kind: "locked",
    title: "Coming soon — use chat or a demo case for now",
  },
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
  const [extracting, setExtracting] = useState(false);
  const [running, setRunning] = useState(false);
  const [pendingExtract, setPendingExtract] = useState(null);
  const [error, setError] = useState(null);
  const [demoCases, setDemoCases] = useState([]);
  const bottomRef = useRef(null);

  useEffect(() => {
    fetchDemoCases()
      .then((data) => setDemoCases(data.cases || []))
      .catch(() => setDemoCases([]));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingExtract, error, running]);

  function pushAnalysis(analysis, lead) {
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
      pushAnalysis(
        analysis,
        "Clinical engine complete. Findings below are engine-verified — not LLM guesses."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function submitCaseText(text) {
    const trimmed = (text || "").trim();
    if (!trimmed || extracting) return;

    setError(null);
    setPendingExtract(null);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: trimmed },
    ]);
    setInput("");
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

  function handleSubmit(event) {
    event.preventDefault();
    submitCaseText(input);
  }

  async function handleQuick(pill) {
    if (pill.kind === "locked") return;
    if (pill.kind === "demo") {
      setError(null);
      setExtracting(true);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-user`,
          role: "user",
          text: `Run demo case: ${pill.label}`,
        },
      ]);
      try {
        const analysis = await analyzeDemo(pill.demoId);
        pushAnalysis(
          analysis,
          "Demo analysis complete. Findings below are engine-verified — open full analysis for detail."
        );
      } catch (err) {
        setError(err.message);
      } finally {
        setExtracting(false);
      }
    }
  }

  return (
    <div className="provider-shell">
      <aside className="provider-sidebar">
        <button className="link-button" onClick={onBack}>← Roles</button>
        <div className="provider-identity">
          <p className="provider-identity-label">Provider</p>
          <p className="provider-identity-name">
            {provider?.name || "Verified clinician"}
          </p>
          {provider?.npi && (
            <p className="muted">NPI {provider.npi}</p>
          )}
        </div>

        <h3 className="sidebar-heading">History</h3>
        <div className="sidebar-history">
          {recents.length === 0 && (
            <p className="muted">No recent reviews yet.</p>
          )}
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
        <div className="provider-hero">
          <h2>What case are you reviewing?</h2>
          <p className="muted">
            Describe the patient in plain language. We&apos;ll extract structured
            fields for you to confirm — then the deterministic engine runs.
          </p>
        </div>

        <div className="quick-pills">
          {QUICK_PROMPTS.map((pill) => (
            <button
              key={pill.id}
              type="button"
              className={`quick-pill ${pill.kind === "locked" ? "quick-pill--locked" : ""}`}
              title={pill.title || ""}
              disabled={pill.kind === "locked" || extracting}
              onClick={() => handleQuick(pill)}
            >
              {pill.label}
              {pill.kind === "locked" && <span className="lock-mark">Locked</span>}
            </button>
          ))}
        </div>

        {demoCases.length > 0 && (
          <p className="muted demo-hint">
            Demo cases unlocked for SPARC review. Manual entry and upload stay locked until later.
          </p>
        )}

        <div className="conversation-thread">
          {messages.length === 0 && (
            <div className="conversation-empty">
              <p>
                Example: &quot;78F with AF and T2DM on warfarin 5 mg daily, aspirin 81 mg,
                ibuprofen PRN, metformin 1000 mg BID. eGFR unknown.&quot;
              </p>
            </div>
          )}

          {messages.map((message) => (
            <div
              key={message.id}
              className={`thread-message thread-message--${message.role}`}
            >
              <p>{message.text}</p>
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
              disabled={extracting || running}
              onEdit={() => setPendingExtract(null)}
              onConfirm={() => runConfirmedExtract(pendingExtract)}
            />
          )}

          {error && <div className="error-banner">{error}</div>}
          <div ref={bottomRef} />
        </div>

        <form className="composer" onSubmit={handleSubmit}>
          <textarea
            rows={3}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Describe the patient, medications, labs, and conditions…"
            disabled={extracting}
          />
          <button
            className="primary-button"
            type="submit"
            disabled={extracting || !input.trim()}
          >
            {extracting ? "Extracting…" : "Extract for confirmation"}
          </button>
        </form>
      </section>
    </div>
  );
}

export default ProviderHome;
