import { useEffect, useRef, useState } from "react";
import {
  analyzeFile,
  analyzeManual,
  extractCase,
  streamAssistant,
} from "../api";
import ConfirmChips from "../components/ConfirmChips";
import PatientFindingCards from "../components/PatientFindingCards";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";

const HELP_INTENTS = [
  {
    id: "review_all",
    label: "Review all of my medications",
    followUp:
      "Let’s review your medications together.\n\n"
      + "Please list the medications you take, including the dose if you know it. You can also "
      + "upload photos of your prescription bottles or a PDF of your medication list. I’ll confirm "
      + "everything with you and ask any remaining questions before we continue.",
  },
  {
    id: "questions",
    label: "I have questions about a medication",
    followUp:
      "Which medication, and what would you like to know? Include any other medicines you take "
      + "so I can check the full picture — or upload a photo or PDF of your labels.",
  },
  {
    id: "side_effect",
    label: "I'm experiencing a side effect",
    followUp:
      "Which medicine and what are you noticing? Include your other medicines too — or upload a "
      + "photo or PDF of your bottles. I’ll show what I understood, then ask for anything still missing.",
  },
  {
    id: "new_med",
    label: "I recently started a new medication",
    followUp:
      "Which medication did you start, and when? Include the rest of your medicine list — or "
      + "upload a photo or PDF — so we can check interactions and dosing together.",
  },
  {
    id: "lower_cost",
    label: "I'm looking for a lower-cost medication or alternative",
    followUp:
      "Which medicine are you hoping to lower the cost of or replace? Include your full list — "
      + "or upload a photo or PDF — so we can look for practical options to discuss with your clinician.",
  },
];

const AGE_PROMPTS = [
  {
    id: "age",
    label: "Age",
    followUp: "How old are you?",
    placeholder: "e.g. 68",
  },
  {
    id: "dob",
    label: "Date of birth",
    followUp: "What’s your date of birth?",
    placeholder: "e.g. March 12, 1957",
  },
];

function PatientHome({ onBack, onAnalyzed }) {
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "system",
      text: "How can I help you today?",
    },
  ]);
  const [input, setInput] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [running, setRunning] = useState(false);
  const [asking, setAsking] = useState(false);
  const [pendingExtract, setPendingExtract] = useState(null);
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [helpIntent, setHelpIntent] = useState(null);
  const [gatherStep, setGatherStep] = useState(null); // intent | age_choice | age | dob | null
  const [caseDraft, setCaseDraft] = useState("");
  const bottomRef = useRef(null);
  const fileRef = useRef(null);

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

    if (gatherStep === "intent") {
      setCaseDraft(trimmed);
      setGatherStep("age_choice");
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-age-ask`,
          role: "system",
          text: "Next, share your age or date of birth.",
        },
      ]);
      return;
    }

    if (gatherStep === "age_choice" || gatherStep === "age" || gatherStep === "dob") {
      const combined = [caseDraft, trimmed].filter(Boolean).join("\n");
      setCaseDraft("");
      setGatherStep(null);
      await extractFromText(combined);
      return;
    }

    if (!helpIntent) setHelpIntent("free_text");

    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      await extractFromText(trimmed);
      return;
    }
    await askAboutReview(trimmed);
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || extracting || running || asking) return;
    setError(null);
    setExtracting(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Uploaded: ${file.name}` },
    ]);
    try {
      const analysis = await analyzeFile(file);
      setGatherStep(null);
      setCaseDraft("");
      pushAnalysis(
        analysis,
        "We checked what we could read from your file. Ask a question about these notes, or update your list to re-check. Talk with your doctor before changing anything."
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExtracting(false);
    }
  }

  const busy = extracting || running || asking;
  const showHelpIntents = !helpIntent && !latestAnalysis && !pendingExtract;
  const showMedUpload = gatherStep === "intent" && !pendingExtract && !latestAnalysis;
  const showAgePrompts = gatherStep === "age_choice" && !pendingExtract && !latestAnalysis;
  const agePrompt = AGE_PROMPTS.find((p) => p.id === gatherStep);

  function chooseHelpIntent(intent) {
    if (busy || helpIntent) return;
    setHelpIntent(intent.id);
    setGatherStep("intent");
    setCaseDraft("");
    setError(null);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: intent.label },
      { id: `${Date.now()}-followup`, role: "system", text: intent.followUp },
    ]);
  }

  function chooseAgePrompt(prompt) {
    if (busy || gatherStep !== "age_choice") return;
    setGatherStep(prompt.id);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: prompt.label },
      { id: `${Date.now()}-age-followup`, role: "system", text: prompt.followUp },
    ]);
  }

  return (
    <div className="patient-shell">
      <button className="link-button" onClick={onBack}>← Back</button>
      <input
        ref={fileRef}
        type="file"
        accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
        hidden
        onChange={handleUpload}
      />

      <div className="conversation-thread">
        {messages.map((message) => (
          <div key={message.id} className={`thread-message thread-message--${message.role}`}>
            {message.text && (
              <p className="thread-message-text">{message.text}{message.streaming ? "…" : ""}</p>
            )}
            {message.analysis && <PatientFindingCards analysis={message.analysis} />}
          </div>
        ))}

        {showHelpIntents && (
          <div className="intent-prompts" role="group" aria-label="How can I help">
            {HELP_INTENTS.map((intent) => (
              <button
                key={intent.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseHelpIntent(intent)}
              >
                {intent.label}
              </button>
            ))}
          </div>
        )}

        {showAgePrompts && (
          <div className="intent-prompts" role="group" aria-label="Age or date of birth">
            {AGE_PROMPTS.map((prompt) => (
              <button
                key={prompt.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseAgePrompt(prompt)}
              >
                {prompt.label}
              </button>
            ))}
          </div>
        )}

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
        {showMedUpload && (
          <button
            type="button"
            className="composer-attach"
            disabled={busy}
            aria-label="Upload photos or a PDF"
            title="Upload photos or a PDF"
            onClick={() => fileRef.current?.click()}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M21.44 11.05l-8.49 8.49a5.25 5.25 0 0 1-7.42-7.42l9.19-9.19a3.5 3.5 0 0 1 4.95 4.95l-9.2 9.19a1.75 1.75 0 0 1-2.47-2.47l8.49-8.48"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
        )}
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
              : gatherStep === "intent"
                ? "List medications and doses, or attach a file…"
                : agePrompt
                  ? agePrompt.placeholder
                  : gatherStep === "age_choice"
                    ? "Or type your age or date of birth…"
                    : helpIntent
                      ? "Type your reply…"
                      : "Or describe what you need…"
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
