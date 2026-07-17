import { useEffect, useRef, useState } from "react";
import {
  analyzeFile,
  analyzeManual,
  autocompleteMedications,
  extractCase,
  streamAssistant,
} from "../api";
import ConfirmChips from "../components/ConfirmChips";
import PatientFindingCards from "../components/PatientFindingCards";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";
import {
  currentMedToken,
  filterMedicationsByPrefix,
  isMedicationPrefix,
  rememberMedicationNames,
} from "../lib/medAutocomplete";

const AUTOCOMPLETE_DEBOUNCE_MS = 180;
const HELP_INTENTS = [
  {
    id: "review_all",
    label: "Review all of my medications",
    followUp:
      "Let’s review your medications together.\n\n"
      + "Type to search, then pick each medication from the suggestions — or upload photos of your "
      + "prescription bottles or a PDF of your list.",
  },
  {
    id: "questions",
    label: "I have questions about a medication",
    followUp:
      "Which medication, and what would you like to know? Type to search and pick medicines from "
      + "the suggestions — including others you take — or upload a photo or PDF.",
  },
  {
    id: "side_effect",
    label: "I'm experiencing a side effect",
    followUp:
      "Which medicine and what are you noticing? Type to search and pick medicines from the "
      + "suggestions — or upload a photo or PDF of your bottles.",
  },
  {
    id: "new_med",
    label: "I recently started a new medication",
    followUp:
      "Which medication did you start, and when? Type to search and pick medicines from the "
      + "suggestions — or upload a photo or PDF — so we can check interactions and dosing.",
  },
  {
    id: "lower_cost",
    label: "I'm looking for a lower-cost medication or alternative",
    followUp:
      "Which medicine are you hoping to lower the cost of or replace? Type to search and pick "
      + "medicines from the suggestions — or upload a photo or PDF.",
  },
];

const AGE_FOLLOW_UP = "How old are you?";
const AGE_PLACEHOLDER = "e.g. 68";
const MIN_AGE = 1;
const MAX_AGE = 120;

const SEX_FOLLOW_UP = "What is your sex?";
const SEX_OPTIONS = [
  { id: "female", label: "Female", sex: "female" },
  { id: "male", label: "Male", sex: "male" },
];

const REPRODUCTIVE_FOLLOW_UP = "Which of these best describes you right now?";
const REPRODUCTIVE_OPTIONS = [
  {
    id: "pregnant",
    label: "Pregnant",
    pregnant: true,
    breastfeeding: false,
    menopausal: false,
  },
  {
    id: "breastfeeding",
    label: "Breastfeeding",
    pregnant: false,
    breastfeeding: true,
    menopausal: false,
  },
  {
    id: "postmenopausal",
    label: "Postmenopausal",
    pregnant: false,
    breastfeeding: false,
    menopausal: true,
  },
  {
    id: "none",
    label: "None of the above",
    pregnant: false,
    breastfeeding: false,
    menopausal: false,
  },
];

const DEMOGRAPHIC_STEPS = new Set(["sex", "reproductive"]);

function sanitizeAgeInput(value) {
  return String(value || "").replace(/\D/g, "").slice(0, 3);
}

function parsePositiveAge(text) {
  const digits = sanitizeAgeInput(text);
  if (!digits || !/^\d+$/.test(digits)) return null;
  const age = Number(digits);
  if (!Number.isInteger(age) || age < MIN_AGE || age > MAX_AGE) return null;
  return age;
}

function suggestAges(text, { limit = 120 } = {}) {
  const digits = sanitizeAgeInput(text);
  const out = [];
  for (let age = MIN_AGE; age <= MAX_AGE; age += 1) {
    const label = String(age);
    if (!digits || label.startsWith(digits)) {
      out.push(label);
      if (out.length >= limit) break;
    }
  }
  return out;
}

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
  const [gatherStep, setGatherStep] = useState(null); // intent | age | sex | reproductive | null
  const [caseDraft, setCaseDraft] = useState("");
  const [profileDraft, setProfileDraft] = useState({});
  const [medSuggestions, setMedSuggestions] = useState([]);
  const [activeSuggestion, setActiveSuggestion] = useState(0);
  const [composerFocused, setComposerFocused] = useState(false);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const autocompleteTimerRef = useRef(null);
  const autocompleteRequestRef = useRef(0);
  const suggestionsListRef = useRef(null);
  const medCatalogRef = useRef(new Map());
  const autocompleteTimer = useRef(null);
  const autocompleteRequest = useRef(0);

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

  async function extractFromText(trimmed, profile = null) {
    setPendingExtract(null);
    setExtracting(true);
    try {
      const response = await extractCase(trimmed);
      const extracted = { ...(response.extracted || {}) };
      if (profile) {
        if (profile.age != null) extracted.age = profile.age;
        if ("sex" in profile) extracted.sex = profile.sex;
        if ("pregnant" in profile) extracted.pregnant = profile.pregnant;
        if ("breastfeeding" in profile) extracted.breastfeeding = profile.breastfeeding;
        if ("menopausal" in profile) extracted.menopausal = profile.menopausal;
      }
      setPendingExtract(extracted);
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

  async function completeDemographicIntake(profile) {
    const medsText = caseDraft.trim();
    const ageBit = profile?.age != null ? String(profile.age) : "";
    const combined = [medsText, ageBit].filter(Boolean).join("\n");
    setCaseDraft("");
    setGatherStep(null);
    setMedSuggestions([]);
    setComposerFocused(false);
    await extractFromText(combined, profile);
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

    if (gatherStep === "intent") {
      // Medications are added only by picking a suggestion — not by free-typing Send.
      if (medSuggestions[activeSuggestion]) {
        addPickedMedication(medSuggestions[activeSuggestion]);
        return;
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-med-pick`,
          role: "system",
          text: "Type to search, then tap a medication from the suggestions list to add it.",
        },
      ]);
      return;
    }

    if (gatherStep === "age") {
      const age = parsePositiveAge(trimmed);
      if (age == null) {
        setMessages((prev) => [
          ...prev,
          { id: `${Date.now()}-user`, role: "user", text: trimmed },
          {
            id: `${Date.now()}-age-invalid`,
            role: "system",
            text: `Please enter your age as a whole number between ${MIN_AGE} and ${MAX_AGE}.`,
          },
        ]);
        setInput("");
        setMedSuggestions([]);
        setActiveSuggestion(0);
        return;
      }
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: String(age) },
        {
          id: `${Date.now()}-sex-ask`,
          role: "system",
          text: SEX_FOLLOW_UP,
        },
      ]);
      setInput("");
      setMedSuggestions([]);
      setComposerFocused(false);
      setProfileDraft({ age });
      setGatherStep("sex");
      return;
    }

    if (DEMOGRAPHIC_STEPS.has(gatherStep)) {
      // Choice chips handle these steps.
      return;
    }

    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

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
  const showHelpIntents = !helpIntent && !latestAnalysis && !pendingExtract;
  const showMedUpload = gatherStep === "intent" && !pendingExtract && !latestAnalysis;
  const showDoneMeds =
    gatherStep === "intent"
    && Boolean(caseDraft.trim())
    && !pendingExtract
    && !latestAnalysis;
  const showSexPrompts = gatherStep === "sex" && !pendingExtract && !latestAnalysis;
  const showReproductivePrompts =
    gatherStep === "reproductive" && !pendingExtract && !latestAnalysis;
  const choiceStep = DEMOGRAPHIC_STEPS.has(gatherStep);
  const autocompleteEnabled =
    !busy
    && !pendingExtract
    && !choiceStep
    && (gatherStep === "intent" || gatherStep === "age");
  const ageAutocomplete = gatherStep === "age";
  const catalogNames = () => [...medCatalogRef.current.values()];

  function setMedSuggestionList(names) {
    rememberMedicationNames(medCatalogRef.current, names);
    setMedSuggestions(names);
  }

  function addPickedMedication(name) {
    const canonical = String(name || "").trim();
    if (!canonical || busy || gatherStep !== "intent") return;
    rememberMedicationNames(medCatalogRef.current, [canonical]);
    setInput("");
    setMedSuggestions([]);
    setActiveSuggestion(0);
    setCaseDraft((prev) => [prev, canonical].filter(Boolean).join("\n"));
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: canonical },
      {
        id: `${Date.now()}-med-ack`,
        role: "system",
        text:
          "Got it. Search and pick another medication, or tap Finished entering my medications "
          + "when your list is complete.",
      },
    ]);
  }

  function updateInput(next) {
    if (ageAutocomplete) {
      const cleaned = sanitizeAgeInput(next);
      setInput(cleaned);
      if (composerFocused) {
        setMedSuggestions(suggestAges(cleaned, { limit: 120 }));
        setActiveSuggestion(0);
      }
      return;
    }

    const show = !busy && gatherStep === "intent";
    if (!show) {
      if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
      setInput(next);
      setMedSuggestions([]);
      return;
    }

    const token = currentMedToken(next);
    const extraNames = catalogNames();
    const suggestionLimit = token.length <= 2 ? 600 : 24;
    const matches = filterMedicationsByPrefix(token, {
      limit: suggestionLimit,
      extraNames,
    });
    // Keep narrowing the open list while DailyMed results catch up.
    const fromShown = medSuggestions.filter((name) =>
      name.toLowerCase().startsWith(token.toLowerCase())
    );
    const nextSuggestions = matches.length ? matches : fromShown;
    if (token && nextSuggestions.length === 0 && !isMedicationPrefix(token, extraNames)) {
      return;
    }

    setInput(next);
    setMedSuggestionList(nextSuggestions);
    setActiveSuggestion(0);

    if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
    if (token.length < 1) {
      setMedSuggestions([]);
      return;
    }

    const requestId = ++autocompleteRequestRef.current;
    autocompleteTimerRef.current = setTimeout(async () => {
      try {
        const response = await autocompleteMedications(token, suggestionLimit);
        if (requestId !== autocompleteRequestRef.current) return;
        const names = (response?.suggestions || [])
          .map((item) => item.name || item)
          .filter(Boolean);
        if (names.length) {
          rememberMedicationNames(medCatalogRef.current, names);
          setMedSuggestionList(
            filterMedicationsByPrefix(token, {
              limit: suggestionLimit,
              extraNames: [...medCatalogRef.current.values()],
            })
          );
          setActiveSuggestion(0);
        }
      } catch {
        // Keep local suggestions already shown.
      }
    }, AUTOCOMPLETE_DEBOUNCE_MS);
  }

  function chooseSuggestion(name) {
    if (ageAutocomplete) {
      setInput(String(name));
      setMedSuggestions([]);
      setActiveSuggestion(0);
      return;
    }
    addPickedMedication(name);
  }

  function handleComposerFocus() {
    setComposerFocused(true);
    if (gatherStep === "age") {
      setMedSuggestions(suggestAges(input, { limit: 120 }));
      setActiveSuggestion(0);
    }
  }

  function handleComposerBlur() {
    setComposerFocused(false);
    if (gatherStep === "age") {
      setMedSuggestions([]);
      setActiveSuggestion(0);
    }
  }

  function chooseHelpIntent(intent) {
    if (busy || helpIntent) return;
    setHelpIntent(intent.id);
    setGatherStep("intent");
    setCaseDraft("");
    setProfileDraft({});
    medCatalogRef.current = new Map();
    setError(null);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: intent.label },
      { id: `${Date.now()}-followup`, role: "system", text: intent.followUp },
    ]);
  }

  function chooseSexOption(option) {
    if (busy || gatherStep !== "sex") return;
    const nextProfile = { ...profileDraft, sex: option.sex };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option.label },
    ]);

    if (option.sex === "female") {
      setProfileDraft(nextProfile);
      setGatherStep("reproductive");
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-reproductive-ask`,
          role: "system",
          text: REPRODUCTIVE_FOLLOW_UP,
        },
      ]);
      return;
    }

    nextProfile.pregnant = false;
    nextProfile.breastfeeding = false;
    setProfileDraft(nextProfile);
    completeDemographicIntake(nextProfile);
  }

  function chooseReproductiveOption(option) {
    if (busy || gatherStep !== "reproductive") return;
    const nextProfile = {
      ...profileDraft,
      pregnant: option.pregnant,
      breastfeeding: option.breastfeeding,
      menopausal: option.menopausal,
    };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option.label },
    ]);
    setProfileDraft(nextProfile);
    completeDemographicIntake(nextProfile);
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
        text: AGE_FOLLOW_UP,
      },
    ]);
    setGatherStep("age");
    setProfileDraft({});
    setInput("");
    setMedSuggestions([]);
    setActiveSuggestion(0);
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

        {showSexPrompts && (
          <div className="intent-prompts" role="group" aria-label="Male or female">
            {SEX_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseSexOption(option)}
              >
                {option.label}
              </button>
            ))}
          </div>
        )}

        {showReproductivePrompts && (
          <div className="intent-prompts" role="group" aria-label="Reproductive status">
            {REPRODUCTIVE_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseReproductiveOption(option)}
              >
                {option.label}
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

      <div className="composer-wrap">
        {autocompleteEnabled
          && medSuggestions.length > 0
          && (gatherStep !== "age" || composerFocused) && (
          <div
            ref={suggestionsListRef}
            className="composer-suggestions"
            role="listbox"
            aria-label={ageAutocomplete ? "Age suggestions" : "Medication suggestions"}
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
            if (gatherStep === "intent") {
              if (medSuggestions[activeSuggestion]) {
                addPickedMedication(medSuggestions[activeSuggestion]);
              }
              return;
            }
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
            inputMode={ageAutocomplete ? "numeric" : undefined}
            pattern={ageAutocomplete ? "[0-9]*" : undefined}
            autoComplete="off"
            onChange={(e) => updateInput(e.target.value)}
            onFocus={handleComposerFocus}
            onBlur={handleComposerBlur}
            onKeyDown={(e) => {
              if (gatherStep === "intent" && medSuggestions.length > 0) {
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
                if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
                  e.preventDefault();
                  addPickedMedication(medSuggestions[activeSuggestion]);
                  return;
                }
                if (e.key === "Escape") {
                  setMedSuggestions([]);
                  return;
                }
              }
              if (
                ageAutocomplete
                && e.key === "Enter"
                && !e.shiftKey
                && parsePositiveAge(input) != null
              ) {
                e.preventDefault();
                setMedSuggestions([]);
                submitText(input);
                return;
              }
              if (autocompleteEnabled && ageAutocomplete && medSuggestions.length > 0) {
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
                if (gatherStep === "intent") return;
                setMedSuggestions([]);
                submitText(input);
              }
            }}
            placeholder={
              latestAnalysis
                ? "Ask a follow-up, or update your medicines…"
                : choiceStep
                  ? "Choose an option above…"
                  : gatherStep === "intent"
                    ? "Type to search, then pick a medication…"
                    : gatherStep === "age"
                      ? AGE_PLACEHOLDER
                      : helpIntent
                        ? "Type your reply…"
                        : "Or describe what you need…"
            }
            disabled={busy || choiceStep}
          />
          <button
            className="primary-button"
            type="submit"
            disabled={
              busy
              || choiceStep
              || (gatherStep === "intent"
                ? medSuggestions.length === 0
                : !input.trim() || (ageAutocomplete && parsePositiveAge(input) == null))
            }
          >            {extracting ? "…" : running ? "…" : asking ? "…" : "Send"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default PatientHome;
