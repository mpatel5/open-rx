import { useEffect, useState } from "react";

const MESSAGE_POLL_MS = 4000;

function formatWhen(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function SubmissionConversation({
  submission,
  viewerRole,
  onLoad,
  onSend,
}) {
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let timerId = null;

    async function loadMessages({ initial = false } = {}) {
      if (initial) {
        setLoading(true);
        setError(null);
      }
      try {
        const result = await onLoad?.(submission.id);
        if (cancelled) return;
        setMessages(Array.isArray(result?.messages) ? result.messages : []);
      } catch (err) {
        if (!cancelled && initial) {
          setError(err?.message || "Could not load messages.");
        }
      } finally {
        if (!cancelled && initial) setLoading(false);
      }
    }

    void loadMessages({ initial: true });
    timerId = window.setInterval(() => {
      void loadMessages();
    }, MESSAGE_POLL_MS);

    return () => {
      cancelled = true;
      if (timerId !== null) window.clearInterval(timerId);
    };
  }, [onLoad, submission.id]);

  async function sendMessage(event) {
    event.preventDefault();
    const body = draft.trim();
    if (!body || sending) return;
    setSending(true);
    setError(null);
    try {
      const result = await onSend?.(submission.id, body);
      if (!result?.message) throw new Error("The message could not be sent.");
      setMessages((current) => [...current, result.message]);
      setDraft("");
    } catch (err) {
      setError(err?.message || "The message could not be sent.");
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="handoff-conversation" aria-label="Private care conversation">
      <div className="handoff-conversation-heading">
        <div>
          <h3>Private conversation</h3>
          <p>Messages are shared only between this patient and the assigned clinician.</p>
        </div>
      </div>
      {loading && <p className="muted" role="status">Loading messages…</p>}
      {!loading && messages.length === 0 && (
        <p className="handoff-conversation-empty">No messages yet. Start the conversation below.</p>
      )}
      <div className="handoff-message-list">
        {messages.map((message) => {
          const own = message.senderRole === viewerRole;
          return (
            <article
              key={message.id}
              className={`handoff-message${own ? " handoff-message--own" : ""}`}
            >
              <strong>{own ? "You" : message.senderRole === "clinician" ? "Clinician" : "Patient"}</strong>
              <p>{message.body}</p>
              <small>{formatWhen(message.createdAt)}</small>
            </article>
          );
        })}
      </div>
      {error && <p className="error-banner" role="alert">{error}</p>}
      <form className="handoff-message-form" onSubmit={sendMessage}>
        <label>
          <span>Message</span>
          <textarea
            value={draft}
            maxLength={2000}
            rows={3}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={viewerRole === "clinician"
              ? "Ask a follow-up question or share the next step…"
              : "Reply to your clinician…"}
          />
        </label>
        <button type="submit" className="primary-button" disabled={!draft.trim() || sending}>
          {sending ? "Sending…" : "Send message"}
        </button>
      </form>
    </section>
  );
}
