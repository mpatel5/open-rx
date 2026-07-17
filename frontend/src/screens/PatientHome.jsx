import { useEffect, useRef, useState } from "react";
import {
  analyzeFile,
  analyzeManual,
  autocompleteMedications,
  disambiguateMedication,
  extractCase,
  streamAssistant,
} from "../api";
import ConfirmChips from "../components/ConfirmChips";
import PatientFindingCards from "../components/PatientFindingCards";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";
import {
  applyMedSuggestion,
  currentMedToken,
  suggestMedications,
} from "../lib/medAutocomplete";

const AUTOCOMPLETE_DEBOUNCE_MS = 180;

function medLabel(med) {
  if (!med) return "";
  if (typeof med === "string") return med.trim();
  return String(med.raw_name || med.name || med.generic_name || "").trim();
}

function replaceMedAt(medications, index, nextLabel) {
  return (medications || []).map((med, i) => {
    if (i !== index) return med;
    if (typeof med === "string") return nextLabel;
    return { ...med, raw_name: nextLabel, name: nextLabel };
  });
}
const HELP_INTENTS = [
  {
    id: "review_all",
    label: "Review all of my medications",
    followUp:
      "Let’s review your medications together.\n\n"
      + "Send one medication at a time (include the dose if you know it), or upload photos of your "
      + "prescription bottles or a PDF of your list. When you’ve added everything, tap "
      + "Finished entering my medications — then I’ll confirm the list and ask any remaining questions.",
  },
  {
    id: "questions",
    label: "I have questions about a medication",
    followUp:
      "Which medication, and what would you like to know? Send medicines one at a time — including "
      + "others you take — or upload a photo or PDF. Tap Finished entering my medications when your "
      + "list is complete.",
  },
  {
    id: "side_effect",
    label: "I'm experiencing a side effect",
    followUp:
      "Which medicine and what are you noticing? Send medicines one at a time — or upload a photo "
      + "or PDF of your bottles. Tap Finished entering my medications when your list is complete.",
  },
  {
    id: "new_med",
    label: "I recently started a new medication",
    followUp:
      "Which medication did you start, and when? Send medicines one at a time — or upload a photo "
      + "or PDF — so we can check interactions and dosing. Tap Finished entering my medications when "
      + "your list is complete.",
  },
  {
    id: "lower_cost",
    label: "I'm looking for a lower-cost medication or alternative",
    followUp:
      "Which medicine are you hoping to lower the cost of or replace? Send medicines one at a time "
      + "— or upload a photo or PDF. Tap Finished entering my medications when your list is complete.",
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
  const [pendingMedMatch, setPendingMedMatch] = useState(null);
  // { extracted, index, entered, candidates, best, phase: "confirm"|"alternatives"|"retype" }
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [helpIntent, setHelpIntent] = useState(null);
  const [gatherStep, setGatherStep] = useState(null); // intent | age_choice | age | dob | null
  const [caseDraft, setCaseDraft] = useState("");
  const [medSuggestions, setMedSuggestions] = useState([]);
  const [activeSuggestion, setActiveSuggestion] = useState(0);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const autocompleteTimerRef = useRef(null);
  const autocompleteRequestRef = useRef(0);
  const suggestionsListRef = useRef(null);
  const autocompleteTimer = useRef(null);
  const autocompleteRequest = useRef(0);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingExtract, pendingMedMatch, error, running, asking]);

  function pushAnalysis(analysis, lead) {
    setLatestAnalysis(analysis);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-analysis`, role: "system", text: lead, analysis },
    ]);
    onAnalyzed?.(analysis);
  }

  function finishMedMatching(extracted) {
    setPendingMedMatch(null);
    setPendingExtract(extracted);
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-system`,
        role: "system",
        text: "Please confirm this looks right before we check your medicines.",
      },
    ]);
  }

  async function startMedMatching(extracted) {
    const meds = extracted?.medications || [];
    if (!meds.length) {
      finishMedMatching(extracted);
      return;
    }
    await presentMedMatch(extracted, 0);
  }

  async function presentMedMatch(extracted, index) {
    const meds = extracted?.medications || [];
    if (index >= meds.length) {
      finishMedMatching(extracted);
      return;
    }
    const entered = medLabel(meds[index]);
    if (!entered) {
      await presentMedMatch(extracted, index + 1);
      return;
    }
    setExtracting(true);
    setError(null);
    try {
      const result = await disambiguateMedication(entered);
      const candidates = result?.candidates || [];
      const best = candidates[0] || null;
      if (!best) {
        setPendingMedMatch({
          extracted,
          index,
          entered,
          candidates: [],
          best: null,
          phase: "retype",
        });
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-nomatch`,
            role: "system",
            text:
              `I couldn’t find a close match for “${entered}”. `
              + "Please type the medication name as it appears on the bottle.",
          },
        ]);
        return;
      }
      setPendingMedMatch({
        extracted,
        index,
        entered,
        candidates,
        best,
        phase: "confirm",
      });
      const same =
        best.normalized_name.trim().toLowerCase() === entered.trim().toLowerCase();
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-match`,
          role: "system",
          text: same
            ? `I matched “${entered}” to ${best.normalized_name}. Is that right?`
            : `For “${entered}”, the closest match is ${best.normalized_name}. Is that right?`,
        },
      ]);
    } catch (err) {
      setError(err.message);
      // Skip matching for this med and continue so intake isn't blocked.
      await presentMedMatch(extracted, index + 1);
    } finally {
      setExtracting(false);
    }
  }

  async function confirmMedMatch() {
    const state = pendingMedMatch;
    if (!state?.best) return;
    const nextExtracted = {
      ...state.extracted,
      medications: replaceMedAt(
        state.extracted.medications,
        state.index,
        state.best.normalized_name
      ),
    };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Yes — ${state.best.normalized_name}` },
    ]);
    setPendingMedMatch(null);
    await presentMedMatch(nextExtracted, state.index + 1);
  }

  async function rejectMedMatch() {
    const state = pendingMedMatch;
    if (!state) return;
    const alternatives = (state.candidates || []).slice(1);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: "That's wrong" },
    ]);
    if (alternatives.length) {
      setPendingMedMatch({ ...state, phase: "alternatives" });
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-alts`,
          role: "system",
          text: "Which of these is right, or type the correct medication name?",
        },
      ]);
      return;
    }
    setPendingMedMatch({ ...state, phase: "retype", best: null });
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-retype`,
        role: "system",
        text: "Please type the correct medication name.",
      },
    ]);
  }

  async function pickAlternative(candidate) {
    const state = pendingMedMatch;
    if (!state || !candidate) return;
    const nextExtracted = {
      ...state.extracted,
      medications: replaceMedAt(
        state.extracted.medications,
        state.index,
        candidate.normalized_name
      ),
    };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: candidate.normalized_name },
    ]);
    setPendingMedMatch(null);
    await presentMedMatch(nextExtracted, state.index + 1);
  }

  async function extractFromText(trimmed) {
    setPendingExtract(null);
    setPendingMedMatch(null);
    setExtracting(true);
    try {
      const response = await extractCase(trimmed);
      const extracted = response.extracted;
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-system`,
          role: "system",
          text: "Thanks — I’ll match each medication to the closest official name so we don’t miss anything from a misspelling.",
        },
      ]);
      await startMedMatching(extracted);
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

    if (pendingMedMatch?.phase === "confirm") {
      // Confirm/reject happens via the match buttons, not free text.
      return;
    }

    if (pendingMedMatch?.phase === "retype" || pendingMedMatch?.phase === "alternatives") {
      setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
      setInput("");
      setExtracting(true);
      try {
        const result = await disambiguateMedication(trimmed);
        const candidates = result?.candidates || [];
        const best = candidates[0] || null;
        if (!best) {
          setPendingMedMatch({
            ...pendingMedMatch,
            entered: trimmed,
            candidates: [],
            best: null,
            phase: "retype",
          });
          setMessages((prev) => [
            ...prev,
            {
              id: `${Date.now()}-nomatch`,
              role: "system",
              text:
                `I still couldn’t find a close match for “${trimmed}”. `
                + "Try another spelling from the bottle label.",
            },
          ]);
          return;
        }
        setPendingMedMatch({
          ...pendingMedMatch,
          entered: trimmed,
          candidates,
          best,
          phase: "confirm",
        });
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-match`,
            role: "system",
            text: `For “${trimmed}”, the closest match is ${best.normalized_name}. Is that right?`,
          },
        ]);
      } catch (err) {
        setError(err.message);
      } finally {
        setExtracting(false);
      }
      return;
    }

    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    if (gatherStep === "intent") {
      setCaseDraft((prev) => [prev, trimmed].filter(Boolean).join("\n"));
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-med-ack`,
          role: "system",
          text:
            "Got it. Add another medication, or tap Finished entering my medications when your "
            + "list is complete.",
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

  useEffect(() => {
    const list = suggestionsListRef.current;
    if (!list) return;
    const active = list.querySelector('[aria-selected="true"]');
    active?.scrollIntoView({ block: "nearest" });
  }, [activeSuggestion, medSuggestions]);

  useEffect(() => {
    return () => {
      if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
    };
  }, []);

  const busy = extracting || running || asking;
  const showHelpIntents = !helpIntent && !latestAnalysis && !pendingExtract && !pendingMedMatch;
  const showMedUpload = gatherStep === "intent" && !pendingExtract && !pendingMedMatch && !latestAnalysis;
  const showDoneMeds =
    gatherStep === "intent"
    && Boolean(caseDraft.trim())
    && !pendingExtract
    && !pendingMedMatch
    && !latestAnalysis;
  const showAgePrompts = gatherStep === "age_choice" && !pendingExtract && !pendingMedMatch && !latestAnalysis;
  const agePrompt = AGE_PROMPTS.find((p) => p.id === gatherStep);
  const autocompleteEnabled =
    !busy
    && !pendingExtract
    && (
      gatherStep === "intent"
      || pendingMedMatch?.phase === "retype"
      || pendingMedMatch?.phase === "alternatives"
    );

  function updateInput(next) {
    setInput(next);
    const show =
      !busy
      && (
        gatherStep === "intent"
        || pendingMedMatch?.phase === "retype"
        || pendingMedMatch?.phase === "alternatives"
      );
    if (!show) {
      if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
      setMedSuggestions([]);
      return;
    }

    const token = currentMedToken(next);
    // Instant local fallback while DailyMed request is in flight / unavailable.
    // High limit so a single letter (e.g. "m") can scroll every matching name.
    const suggestionLimit = token.length <= 2 ? 600 : 24;
    setMedSuggestions(suggestMedications(next, { limit: suggestionLimit }));
    setActiveSuggestion(0);

    if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
    if (token.length < 1) return;

    const requestId = ++autocompleteRequestRef.current;
    autocompleteTimerRef.current = setTimeout(async () => {
      try {
        const response = await autocompleteMedications(token, suggestionLimit);
        if (requestId !== autocompleteRequestRef.current) return;
        const names = (response?.suggestions || [])
          .map((item) => item.name || item)
          .filter(Boolean);
        if (names.length) {
          setMedSuggestions(names);
          setActiveSuggestion(0);
        }
      } catch {
        // Keep local suggestions already shown.
      }
    }, AUTOCOMPLETE_DEBOUNCE_MS);
  }

  function chooseSuggestion(name) {
    const next = applyMedSuggestion(input, name);
    setInput(next);
    setMedSuggestions([]);
    setActiveSuggestion(0);
  }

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

  function finishMedicationList() {
    if (busy || gatherStep !== "intent" || !caseDraft.trim()) return;
    setError(null);
    setMedSuggestions([]);
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: "Finished entering my medications",
      },
      {
        id: `${Date.now()}-age-ask`,
        role: "system",
        text: "Next, share your age or date of birth.",
      },
    ]);
    setGatherStep("age_choice");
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

        {showDoneMeds && (
          <div className="intent-prompts" role="group" aria-label="Finish medication list">
            <button
              type="button"
              className="intent-prompt"
              disabled={busy}
              onClick={finishMedicationList}
            >
              Finished entering my medications
            </button>
          </div>
        )}

        {pendingMedMatch?.phase === "confirm" && pendingMedMatch.best && (
          <div className="med-match-actions" role="group" aria-label="Confirm medication match">
            <button
              type="button"
              className="primary-button"
              disabled={busy}
              onClick={confirmMedMatch}
            >
              That&apos;s right
            </button>
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={rejectMedMatch}
            >
              That&apos;s wrong
            </button>
          </div>
        )}

        {pendingMedMatch?.phase === "alternatives" && (
          <div className="intent-prompts" role="group" aria-label="Other medication matches">
            {(pendingMedMatch.candidates || []).slice(1).map((candidate) => (
              <button
                key={candidate.rxcui}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => pickAlternative(candidate)}
              >
                {candidate.normalized_name}
              </button>
            ))}
            <button
              type="button"
              className="intent-prompt"
              disabled={busy}
              onClick={() => {
                setPendingMedMatch({ ...pendingMedMatch, phase: "retype", best: null });
                setMessages((prev) => [
                  ...prev,
                  {
                    id: `${Date.now()}-retype`,
                    role: "system",
                    text: "Please type the correct medication name.",
                  },
                ]);
              }}
            >
              None of these — I&apos;ll retype
            </button>
          </div>
        )}

        {pendingExtract && !pendingMedMatch && (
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

      <div className="composer-wrap">
        {autocompleteEnabled && medSuggestions.length > 0 && (
          <div
            ref={suggestionsListRef}
            className="composer-suggestions"
            role="listbox"
            aria-label="Medication suggestions"
          >
            {medSuggestions.map((name, index) => (
              <button
                key={name}
                type="button"
                role="option"
                aria-selected={index === activeSuggestion}
                className={
                  index === activeSuggestion
                    ? "composer-suggestion composer-suggestion--active"
                    : "composer-suggestion"
                }
                onMouseDown={(event) => {
                  event.preventDefault();
                  chooseSuggestion(name);
                }}
              >
                {name}
              </button>
            ))}
          </div>
        )}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            setMedSuggestions([]);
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
            onChange={(e) => updateInput(e.target.value)}
            onKeyDown={(e) => {
              if (autocompleteEnabled && medSuggestions.length > 0) {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  setActiveSuggestion((i) => (i + 1) % medSuggestions.length);
                  return;
                }
                if (e.key === "ArrowUp") {
                  e.preventDefault();
                  setActiveSuggestion((i) => (i - 1 + medSuggestions.length) % medSuggestions.length);
                  return;
                }
                if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey && medSuggestions[activeSuggestion])) {
                  e.preventDefault();
                  chooseSuggestion(medSuggestions[activeSuggestion]);
                  return;
                }
                if (e.key === "Escape") {
                  setMedSuggestions([]);
                  return;
                }
              }
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                setMedSuggestions([]);
                submitText(input);
              }
            }}
            placeholder={
              latestAnalysis
                ? "Ask a follow-up, or update your medicines…"
                : pendingMedMatch?.phase === "retype" || pendingMedMatch?.phase === "alternatives"
                  ? "Type the correct medication name…"
                  : gatherStep === "intent"
                  ? "Add a medication and dose…"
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
    </div>
  );
}

export default PatientHome;
