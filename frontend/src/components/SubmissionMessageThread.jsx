import { useEffect, useState } from "react";

function formatWhen(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

/**
 * Review-scoped patient ↔ clinician messaging for a handoff submission.
 */
export default function SubmissionMessageThread({
  submission,
  role,
  loadMessages,
  sendMessage,
}) {
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!submission?.id || typeof loadMessages !== "function") return undefined;
    let cancelled = false;
    setLoading(true);
    setError(null);
    loadMessages(submission.id)
      .then((result) => {
        if (!cancelled) {
          setMessages(Array.isArray(result?.messages) ? result.messages : []);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err?.message || "Could not load messages.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [submission?.id, loadMessages]);

  async function handleSend(event) {
    event.preventDefault();
    const body = draft.trim();
    if (!body || sending || !submission?.id) return;
    setSending(true);
    setError(null);
    try {
      const result = await sendMessage?.(submission.id, body);
      const message = result?.message;
      if (message) {
        setMessages((current) => [...current, message]);
        setDraft("");
      }
    } catch (err) {
      setError(err?.message || "Could not send the message.");
    } finally {
      setSending(false);
    }
  }

  if (!submission) return null;

  return (
    <section className="submission-thread" aria-label="Review messages">
      <header className="submission-thread-header">
        <h3>Messages about this review</h3>
        <p className="muted">
          {role === "patient"
            ? `Conversation with ${submission.clinicianName || "your clinician"}`
            : `Conversation with ${submission.patientName || "the patient"}`}
        </p>
      </header>

      {loading && <p className="muted" role="status">Loading messages…</p>}
      {error && <p className="error-banner" role="alert">{error}</p>}

      {!loading && messages.length === 0 && (
        <p className="muted">No messages yet. Ask a clarifying question about this review.</p>
      )}

      <div className="submission-thread-list">
        {messages.map((message) => (
          <article
            key={message.id}
            className={`submission-thread-message submission-thread-message--${message.senderRole}`}
          >
            <header>
              <strong>{message.senderRole === "patient" ? "Patient" : "Clinician"}</strong>
              <span>{formatWhen(message.createdAt)}</span>
            </header>
            <p>{message.body}</p>
          </article>
        ))}
      </div>

      <form className="submission-thread-compose" onSubmit={handleSend}>
        <label>
          <span className="sr-only">Message</span>
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            rows={3}
            maxLength={4000}
            placeholder="Write a message about this review…"
            disabled={sending}
          />
        </label>
        <button type="submit" className="primary-button" disabled={sending || !draft.trim()}>
          {sending ? "Sending…" : "Send message"}
        </button>
      </form>
    </section>
  );
}
