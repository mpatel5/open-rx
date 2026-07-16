import { useEffect, useRef, useState } from "react";
import { extractCase, fetchDemoCases, analyzeDemo } from "../api";
import ConfirmChips from "../components/ConfirmChips";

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
  onAnalyzed,
  onBack,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [extracting, setExtracting] = useState(false);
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
  }, [messages, pendingExtract, error]);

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
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-system`,
            role: "system",
            text: "Demo analysis complete. Open the findings dashboard for the full review.",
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
                <button
                  className="secondary-button"
                  onClick={() => onOpenFullAnalysis(message.analysis)}
                >
                  Open findings dashboard →
                </button>
              )}
            </div>
          ))}

          {pendingExtract && (
            <ConfirmChips
              extracted={pendingExtract}
              confirming={false}
              disabled={extracting}
              onEdit={() => setPendingExtract(null)}
              onConfirm={() => {
                // Slice 2 wires engine run; for now keep chips confirmable as a gate.
                setMessages((prev) => [
                  ...prev,
                  {
                    id: `${Date.now()}-system`,
                    role: "system",
                    text: "Confirmed. Engine run lands in the next slice — use a demo pill to analyze today.",
                    extracted: pendingExtract,
                  },
                ]);
                setPendingExtract(null);
              }}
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
