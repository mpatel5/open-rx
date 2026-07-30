import { useState } from "react";
import { askAssistant } from "../api";

const PLACEHOLDER = {
  clinician: "e.g. Why is spironolactone flagged for review?",
  patient: "e.g. Why should I ask about my metformin?",
};

function AssistantBox({ report, audience }) {
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState([]);
  const [loading, setLoading] = useState(false);

  const available = report?.llm_available;

  async function handleAsk(event) {
    event.preventDefault();
    const q = question.trim();
    if (!q || loading) return;
    setLoading(true);
    setQuestion("");
    try {
      const response = await askAssistant({
        question: q,
        context: report.summary,
        audience,
      });
      setExchanges((prev) => [
        ...prev,
        { q, a: response.answer || response.message || "No answer available." },
      ]);
    } catch (err) {
      setExchanges((prev) => [...prev, { q, a: `Error: ${err.message}` }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="assistant">
      <h3>Ask about this review</h3>
      {!available && (
        <p className="muted">
          Assistant is offline (no LLM configured). Findings above are complete
          without it.
        </p>
      )}

      {exchanges.map((exchange, index) => (
        <div className="assistant-exchange" key={index}>
          <p className="assistant-q">{exchange.q}</p>
          <p className="assistant-a">{exchange.a}</p>
        </div>
      ))}
      {loading && <p className="muted">Thinking…</p>}

      <form onSubmit={handleAsk} className="assistant-form">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={PLACEHOLDER[audience] || PLACEHOLDER.clinician}
          disabled={!available || loading}
          maxLength={500}
        />
        <button type="submit" disabled={!available || loading || !question.trim()}>
          Ask
        </button>
      </form>
      <p className="assistant-disclaimer">
        Answers are drawn only from this review's findings — verify before acting.
      </p>
    </div>
  );
}

export default AssistantBox;
