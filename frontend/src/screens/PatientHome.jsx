import { useEffect, useRef, useState } from "react";
import {
  analyzeFile,
  analyzeManual,
  autocompleteAllergyAllergens,
  autocompleteMedications,
  evaluateAdaptiveIntake,
  fetchAllergyOptions,
  streamAssistant,
  streamMedicationQuestion,
} from "../api";
import IntakeProgress from "../components/IntakeProgress";
import PatientConfirmSummary from "../components/PatientConfirmSummary";
import PatientFindingCards from "../components/PatientFindingCards";
import ReviewProgress, { REVIEW_STEPS } from "../components/ReviewProgress";
import {
  ALLERGY_PROMPT,
  ALLERGY_EMERGENCY_OPTIONS,
  ALLERGY_REACTION_TIMING_OPTIONS,
  ALLERGY_RECHALLENGE_OPTIONS,
  ALLERGY_WHEN_OPTIONS,
  CONFIRM_PROMPT,
  LAB_PROMPT,
  MED_FOLLOWUP_INTRO,
  adaptiveIntakePayload,
  allergyDisplayLabel,
  allergyEmergencyPrompt,
  allergyReactionPrompt,
  allergyRechallengePrompt,
  allergyRecordKey,
  allergyRecordsEqual,
  allergyTimingPrompt,
  allergyWhenPrompt,
  annotateAllergiesForAnalysis,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  flattenLabFields,
  labWhyForKey,
  mergeAllergyRecords,
  normalizeAllergyOptions,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
} from "../lib/adaptiveIntake";
import { intakeFromExtracted, looksLikeCaseUpdate } from "../lib/conversation";
import { evidenceLinksForAction } from "../lib/evidenceLinks";
import { computePatientIntakeProgress } from "../lib/patientIntakeProgress";
import { enrichAnalysisWithIntake } from "../lib/patientReviewPresentation";
import {
  choicesForMedicationQuestionMenu,
  medicationQuestionAsk,
  MEDICATION_QUESTION_FOLLOW_UP,
  questionTextForSuggestion,
  applyGateAnswer,
  extractOtherMedicationFromQuestion,
  requiredGatesForMedicationQuestion,
} from "../lib/medicationQuestion";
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
    followUp: MEDICATION_QUESTION_FOLLOW_UP,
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

const REPRODUCTIVE_FOLLOW_UP =
  "Which of these best describes you right now?\n\n"
  + "(Pregnant / Breastfeeding / Postmenopausal / None of the above)";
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
const CHOICE_STEPS = new Set([
  "sex",
  "reproductive",
  "allergies",
  "allergy_list_pick",
  "allergy_reaction",
  "allergy_timing",
  "allergy_emergency",
  "allergy_when",
  "allergy_rechallenge",
  "labs",
  "med_followup",
  "confirm",
]);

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
  const [latestAnalysis, setLatestAnalysis] = useState(null);
  const [error, setError] = useState(null);
  const [helpIntent, setHelpIntent] = useState(null);
  const [gatherStep, setGatherStep] = useState(null);
  const [mqMedication, setMqMedication] = useState(null);
  const [mqQuestion, setMqQuestion] = useState("");
  const [mqQuestionId, setMqQuestionId] = useState(null);
  const [mqQuestionMenu, setMqQuestionMenu] = useState("topics");
  const [mqFacts, setMqFacts] = useState({});
  const [mqGate, setMqGate] = useState(null);
  const [caseDraft, setCaseDraft] = useState("");
  const [profileDraft, setProfileDraft] = useState({});
  const [selectedAllergies, setSelectedAllergies] = useState([]);
  const [selectedReactions, setSelectedReactions] = useState([]);
  const [selectedEmergency, setSelectedEmergency] = useState([]);
  const [allergyReactionOptions, setAllergyReactionOptions] = useState([]);
  const [labDraft, setLabDraft] = useState({});
  const [labPanels, setLabPanels] = useState([]);
  const [followUpQueue, setFollowUpQueue] = useState([]);
  const [followUpMedIndex, setFollowUpMedIndex] = useState(0);
  const [followUpQuestionIndex, setFollowUpQuestionIndex] = useState(0);
  const [allergyChipOptions, setAllergyChipOptions] = useState([]);
  const [selectedAllergyOptionIds, setSelectedAllergyOptionIds] = useState([]);
  const [selectedOtherAllergyRecords, setSelectedOtherAllergyRecords] = useState([]);
  const [allergySuggestions, setAllergySuggestions] = useState([]);
  const [pendingListMedAllergies, setPendingListMedAllergies] = useState([]);
  const [reviewTick, setReviewTick] = useState(0);
  const [progressFloor, setProgressFloor] = useState(0);
  const [medSuggestions, setMedSuggestions] = useState([]);
  const [activeSuggestion, setActiveSuggestion] = useState(0);
  const [composerFocused, setComposerFocused] = useState(false);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const autocompleteTimerRef = useRef(null);
  const autocompleteRequestRef = useRef(0);
  const suggestionsListRef = useRef(null);
  const medCatalogRef = useRef(new Map());
  const editReturnToConfirmRef = useRef(false);
  const autocompleteTimer = useRef(null);
  const autocompleteRequest = useRef(0);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, error, running, asking, gatherStep, reviewTick]);

  function pushAnalysis(analysis, lead) {
    setLatestAnalysis(analysis);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-analysis`, role: "system", text: lead, analysis },
    ]);
    onAnalyzed?.(analysis);
  }

  function medicationsFromDraft(text = caseDraft) {
    return String(text || "")
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
  }

  function beginAgeStep(profile) {
    setProfileDraft(profile);
    setGatherStep("age");
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-age-ask`, role: "system", text: AGE_FOLLOW_UP },
    ]);
  }

  function continueAfterAllergyIntake(profile) {
    if (resumeAfterSectionEdit(profile)) return;
    if (profile?.age == null) {
      beginAgeStep(profile);
      return;
    }
    if (!profile?.sex) {
      setProfileDraft(profile);
      setGatherStep("sex");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-sex-ask`, role: "system", text: SEX_FOLLOW_UP },
      ]);
      return;
    }
    if (
      profile.sex === "female"
      && profile.pregnant == null
      && profile.menopausal == null
    ) {
      setProfileDraft(profile);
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
    beginLabsStep(profile);
  }

  async function beginAllergyStep(profile) {
    const medications = profile.medications || medicationsFromDraft();
    const next = { ...profile, medications };
    setProfileDraft(next);
    setSelectedAllergies([]);
    setSelectedAllergyOptionIds([]);
    setSelectedOtherAllergyRecords([]);
    setAllergySuggestions([]);
    setPendingListMedAllergies([]);
    setGatherStep("allergies");
    setAllergyChipOptions(recommendAllergyOptions(medications));
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-allergy-ask`, role: "system", text: ALLERGY_PROMPT },
    ]);

    try {
      const result = await fetchAllergyOptions(medications);
      const normalized = normalizeAllergyOptions(result?.options);
      if (normalized.length) setAllergyChipOptions(normalized);
    } catch {
      // Offline → keep fallback chips (list / other / NKDA).
    }
  }

  function beginAllergyReactionStep(profile) {
    const options = recommendAllergyReactionOptions(profile.allergies || []);
    setAllergyReactionOptions(options);
    setSelectedReactions([]);
    setSelectedEmergency([]);
    setGatherStep("allergy_reaction");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-allergy-reaction`,
        role: "system",
        text: allergyReactionPrompt(options),
      },
    ]);
  }

  function answeredQuestionIdsFromProfile(profile) {
    const ids = new Set();
    for (const answers of Object.values(profile?.medFollowUps || {})) {
      Object.keys(answers || {}).forEach((id) => ids.add(id));
    }
    return [...ids];
  }

  async function resolveLabPanels(profile) {
    try {
      const result = await evaluateAdaptiveIntake(
        adaptiveIntakePayload(profile, {
          answeredQuestionIds: answeredQuestionIdsFromProfile(profile),
        })
      );
      if (Array.isArray(result?.lab_panels) && result.lab_panels.length) {
        return result.lab_panels.map((panel) => ({
          id: panel.id,
          title: panel.title,
          labs: (panel.labs || [])
            .filter((lab) => lab?.key !== "egfr")
            .map((lab) => ({
              ...lab,
              why: lab.why || labWhyForKey(lab.key),
            })),
        })).filter((panel) => panel.labs.length > 0);
      }
    } catch {
      // No local med→lab pattern catalog — skip labs when the engine is unreachable.
    }
    return [];
  }

  async function beginLabsStep(profile) {
    setGatherStep("labs");
    setLabDraft({});
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-lab-loading`,
        role: "system",
        text: "Checking medication labeling for labs that may sharpen this review…",
      },
    ]);
    const panels = await resolveLabPanels(profile);
    setLabPanels(panels);
    if (!panels.length) {
      if (resumeAfterSectionEdit(profile)) return;
      await beginMedFollowUpOrConfirm(profile);
      return;
    }
    const detail = panels
      .map((panel) => (
        `${panel.title}\n`
        + panel.labs
          .map((lab) => {
            const why = lab.why || labWhyForKey(lab.key);
            return why ? `${lab.label} — ${why}` : lab.label;
          })
          .join("\n")
      ))
      .join("\n\n");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-lab-ask`,
        role: "system",
        text: `${LAB_PROMPT}\n\n${detail}`,
      },
    ]);
  }

  async function beginMedFollowUpOrConfirm(profile) {
    setGatherStep("med_followup");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-followup-loading`,
        role: "system",
        text: "Comparing your answers with medication labeling for any high-risk follow-ups…",
      },
    ]);
    let queue = [];
    let nextProfile = profile;
    try {
      const result = await evaluateAdaptiveIntake(
        adaptiveIntakePayload(profile, {
          answeredQuestionIds: answeredQuestionIdsFromProfile(profile),
        })
      );
      queue = Array.isArray(result?.follow_ups) ? result.follow_ups : [];
      // Persist other numeric derived labs, but never surface eGFR as patient-entered input
      // (it is calculated from creatinine + age + sex at review time).
      if (result?.labs && typeof result.labs === "object") {
        const derived = {};
        for (const [key, value] of Object.entries(result.labs)) {
          if (key === "egfr" || key === "crcl") continue;
          if (typeof value === "number" && Number.isFinite(value)) derived[key] = value;
        }
        if (Object.keys(derived).length) {
          nextProfile = {
            ...profile,
            labs: { ...(profile.labs || {}), ...derived },
          };
          setProfileDraft(nextProfile);
        }
      }
    } catch {
      queue = [];
    }
    if (!queue.length) {
      beginConfirmStep(nextProfile);
      return;
    }
    setFollowUpQueue(queue);
    setFollowUpMedIndex(0);
    setFollowUpQuestionIndex(0);
    const first = queue[0];
    const question = first.questions[0];
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-followup-intro`, role: "system", text: MED_FOLLOWUP_INTRO },
      {
        id: `${Date.now()}-followup-med`,
        role: "system",
        text: `${first.medication}\n\n${question.prompt}`,
      },
    ]);
  }

  function beginConfirmStep(profile) {
    editReturnToConfirmRef.current = false;
    setProfileDraft(profile);
    setGatherStep("confirm");
    setInput("");
    setMedSuggestions([]);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-confirm`, role: "system", text: CONFIRM_PROMPT },
    ]);
  }

  function resumeAfterSectionEdit(profile) {
    if (!editReturnToConfirmRef.current) return false;
    beginConfirmStep(profile);
    return true;
  }

  function completeDemographicIntake(profile) {
    const medications = medicationsFromDraft();
    const next = { ...profile, medications };
    setCaseDraft(medications.join("\n"));
    setMedSuggestions([]);
    setComposerFocused(false);
    if (resumeAfterSectionEdit(next)) return;
    beginLabsStep(next);
  }

  function profileToExtracted(profile) {
    const conditions = [...(profile.conditions || [])];
    for (const answers of Object.values(profile.medFollowUps || {})) {
      if (answers?.indication && !conditions.includes(answers.indication)) {
        conditions.push(answers.indication);
      }
    }
    const allergyDetails = profile.allergyDetails || {};
    const allergies = annotateAllergiesForAnalysis(
      profile.allergies || [],
      allergyDetails
    );
    return {
      medications: profile.medications || [],
      age: profile.age ?? null,
      sex: profile.sex ?? null,
      pregnant: profile.pregnant,
      breastfeeding: profile.breastfeeding,
      menopausal: profile.menopausal,
      allergies,
      allergies_reviewed: Boolean(profile.allergies_reviewed || allergies.length),
      labs: profile.labs || {},
      conditions,
      allergyDetails,
      medFollowUps: profile.medFollowUps || {},
    };
  }

  async function runConfirmed(profile) {
    const extracted = profileToExtracted(profile);
    if (!extracted.medications?.length || running) return;
    setRunning(true);
    setReviewTick(0);
    setGatherStep("reviewing");
    setError(null);
    const started = Date.now();
    const tickTimer = setInterval(() => {
      const elapsed = Date.now() - started;
      const nextTick = Math.min(REVIEW_STEPS.length, Math.floor(elapsed / 300) + 1);
      setReviewTick(nextTick);
    }, 300);
    try {
      const analysis = await analyzeManual(intakeFromExtracted(extracted));
      const enriched = enrichAnalysisWithIntake(analysis, profile);
      setReviewTick(REVIEW_STEPS.length);
      setGatherStep(null);
      pushAnalysis(
        enriched,
        "I reviewed your medications with the details you shared. Here’s what stood out for you to discuss with your doctor or pharmacist."
      );
    } catch (err) {
      setError(err.message);
      setGatherStep("confirm");
    } finally {
      clearInterval(tickTimer);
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

    if (gatherStep === "intent" || gatherStep === "mq_medication") {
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

    if (gatherStep === "mq_question") {
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: trimmed },
      ]);
      setInput("");
      setMqQuestion(trimmed);
      setMqQuestionId(mqQuestionId || "other");
      advanceMedicationQuestion(trimmed, mqQuestionId || "other", mqFacts);
      return;
    }

    if (gatherStep === "mq_gate" && mqGate?.freeText) {
      if (mqGate.id === "other_medication") {
        // Other medicine must be picked from autocomplete — not free-typed Send.
        if (medSuggestions[activeSuggestion]) {
          addPickedMedication(medSuggestions[activeSuggestion]);
          return;
        }
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-med-pick`,
            role: "system",
            text: "Type to search, then tap a medication from the suggestions list.",
          },
        ]);
        return;
      }
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: trimmed },
      ]);
      setInput("");
      const nextFacts = applyGateAnswer(
        mqFacts,
        mqGate.id,
        trimmed,
        mqQuestion,
        mqMedication
      );
      setMqFacts(nextFacts);
      advanceMedicationQuestion(mqQuestion, mqQuestionId, nextFacts);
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
        ...(editReturnToConfirmRef.current
          ? []
          : [{
            id: `${Date.now()}-sex-ask`,
            role: "system",
            text: SEX_FOLLOW_UP,
          }]),
      ]);
      setInput("");
      setMedSuggestions([]);
      setComposerFocused(false);
      const nextProfile = { ...profileDraft, age };
      setProfileDraft(nextProfile);
      if (resumeAfterSectionEdit(nextProfile)) return;
      setGatherStep("sex");
      return;
    }

    if (DEMOGRAPHIC_STEPS.has(gatherStep) || CHOICE_STEPS.has(gatherStep) || gatherStep === "lab_enter") {
      // Choice chips / structured forms handle these steps.
      return;
    }

    if (gatherStep === "allergy_reaction_other") {
      const details = {
        ...(profileDraft.allergyDetails || {}),
        otherDescription: trimmed,
      };
      const nextProfile = { ...profileDraft, allergyDetails: details };
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: trimmed },
      ]);
      setInput("");
      setProfileDraft(nextProfile);
      beginAllergyTimingStep(nextProfile);
      return;
    }

    if (gatherStep === "allergy_other") {
      // Must pick an RxNorm suggestion — leftover typed text is never auto-accepted.
      if (allergySuggestions[activeSuggestion]) {
        addAllergyFromRxNormSuggestion(allergySuggestions[activeSuggestion]);
        return;
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-allergy-pick`,
          role: "system",
          text:
            "Type to search, then tap an allergy from the suggestions list — "
            + "or choose “I can’t find it” to save what you typed.",
        },
      ]);
      return;
    }

    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    if (!helpIntent) setHelpIntent("free_text");

    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      // Free-text case updates after analysis — restart a simple review path.
      setCaseDraft(trimmed);
      beginAllergyStep({ medications: medicationsFromDraft(trimmed) });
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
  const showHelpIntents = !helpIntent && !latestAnalysis && !gatherStep;
  const showMedUpload = (gatherStep === "intent" || gatherStep === "mq_medication") && !latestAnalysis;
  const showMqTopics =
    Boolean(mqMedication)
    && !latestAnalysis
    && !asking
    && gatherStep === "mq_question";
  const mqQuestionChoices = choicesForMedicationQuestionMenu(mqQuestionMenu);
  const mqOnTopicScreen = mqQuestionMenu !== "topics";
  const showMqGate = gatherStep === "mq_gate" && !latestAnalysis && Boolean(mqGate);
  const showDoneMeds =
    gatherStep === "intent"
    && Boolean(caseDraft.trim())
    && !latestAnalysis;
  const showSexPrompts = gatherStep === "sex" && !latestAnalysis;
  const showReproductivePrompts = gatherStep === "reproductive" && !latestAnalysis;
  const allergyOptions = (allergyChipOptions.length
    ? allergyChipOptions
    : recommendAllergyOptions(profileDraft.medications || [])
  );
  const showAllergyPrompts = gatherStep === "allergies" && !latestAnalysis;
  const showAllergyListPick = gatherStep === "allergy_list_pick" && !latestAnalysis;
  const showAllergyReactionPrompts = gatherStep === "allergy_reaction" && !latestAnalysis;
  const showAllergyTimingPrompts = gatherStep === "allergy_timing" && !latestAnalysis;
  const showAllergyEmergencyPrompts = gatherStep === "allergy_emergency" && !latestAnalysis;
  const showAllergyWhenPrompts = gatherStep === "allergy_when" && !latestAnalysis;
  const showAllergyRechallengePrompts = gatherStep === "allergy_rechallenge" && !latestAnalysis;
  const showLabPrompts = gatherStep === "labs" && labPanels.length > 0 && !latestAnalysis;
  const showLabEnter = gatherStep === "lab_enter" && !latestAnalysis;
  const currentFollowUp = followUpQueue[followUpMedIndex] || null;
  const currentFollowUpQuestion = currentFollowUp?.questions?.[followUpQuestionIndex] || null;
  const showMedFollowUp = gatherStep === "med_followup" && currentFollowUpQuestion && !latestAnalysis;
  const showConfirm = gatherStep === "confirm" && !latestAnalysis;
  const showReviewing = gatherStep === "reviewing" || running;
  const choiceStep = CHOICE_STEPS.has(gatherStep);
  const intakeProgressRaw = computePatientIntakeProgress({
    helpIntent,
    gatherStep: latestAnalysis ? null : gatherStep,
    profile: profileDraft,
    followUpQueue,
    followUpMedIndex,
    followUpQuestionIndex,
    mqMedication,
    mqQuestion,
    mqQuestionId,
    mqFacts,
    mqGate,
  });
  const intakeProgress = intakeProgressRaw
    ? {
      ...intakeProgressRaw,
      percent: Math.max(progressFloor, intakeProgressRaw.percent),
    }
    : null;

  useEffect(() => {
    setProgressFloor(0);
  }, [helpIntent]);

  useEffect(() => {
    if (!intakeProgressRaw) return;
    setProgressFloor((prev) => Math.max(prev, intakeProgressRaw.percent));
  }, [intakeProgressRaw?.percent, intakeProgressRaw?.current, intakeProgressRaw?.total, intakeProgressRaw?.mode]);

  const mqOtherMedGate =
    gatherStep === "mq_gate" && mqGate?.id === "other_medication";
  const autocompleteEnabled =
    !busy
    && !latestAnalysis
    && (
      gatherStep === "intent"
      || gatherStep === "mq_medication"
      || mqOtherMedGate
      || gatherStep === "age"
      || gatherStep === "allergy_other"
    );
  const ageAutocomplete = gatherStep === "age";
  const allergyAutocomplete = gatherStep === "allergy_other";
  const catalogNames = () => [...medCatalogRef.current.values()];

  function setMedSuggestionList(names) {
    rememberMedicationNames(medCatalogRef.current, names);
    setMedSuggestions(names);
  }

  function addPickedMedication(name) {
    const canonical = String(name || "").trim();
    if (!canonical || busy) return;

    if (gatherStep === "mq_medication") {
      rememberMedicationNames(medCatalogRef.current, [canonical]);
      setInput("");
      setMedSuggestions([]);
      setActiveSuggestion(0);
      setMqMedication(canonical);
      setMqQuestionMenu("topics");
      setGatherStep("mq_question");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: canonical },
        {
          id: `${Date.now()}-mq-ask`,
          role: "system",
          text: medicationQuestionAsk(canonical),
        },
      ]);
      return;
    }

    if (gatherStep === "mq_gate" && mqGate?.id === "other_medication") {
      rememberMedicationNames(medCatalogRef.current, [canonical]);
      setInput("");
      setMedSuggestions([]);
      setActiveSuggestion(0);
      const nextFacts = applyGateAnswer(
        mqFacts,
        mqGate.id,
        canonical,
        mqQuestion,
        mqMedication
      );
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: canonical },
      ]);
      setMqFacts(nextFacts);
      advanceMedicationQuestion(mqQuestion, mqQuestionId, nextFacts);
      return;
    }

    if (gatherStep !== "intent") return;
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

  function advanceMedicationQuestion(questionText, questionId, facts) {
    const medication = mqMedication;
    if (!medication || !questionText) return;
    const inferredOther = extractOtherMedicationFromQuestion(questionText, medication);
    const nextFacts = { ...facts };
    if (inferredOther && nextFacts.other_medication == null) {
      nextFacts.other_medication = inferredOther;
    }
    const gates = requiredGatesForMedicationQuestion({
      medication,
      questionText,
      questionId,
      facts: nextFacts,
    });
    setMqFacts(nextFacts);
    if (gates.length) {
      const gate = gates[0];
      setMqGate(gate);
      setGatherStep("mq_gate");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-mq-gate`, role: "system", text: gate.prompt },
      ]);
      return;
    }
    setMqGate(null);
    void answerMedicationQuestion(medication, questionText, nextFacts);
  }

  function returnToMedicationQuestionTopics() {
    if (busy || !mqMedication) return;
    if (gatherStep !== "mq_question" && gatherStep !== "mq_gate") return;
    if (gatherStep === "mq_question" && mqQuestionMenu === "topics") return;

    setMqQuestionMenu("topics");
    setGatherStep("mq_question");
    setMqGate(null);
    setMqQuestion("");
    setMqQuestionId(null);
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-mq-topics`,
        role: "system",
        text: medicationQuestionAsk(mqMedication),
      },
    ]);
  }

  function chooseMedicationQuestion(suggestion) {
    if (busy || !mqMedication || gatherStep !== "mq_question") return;

    if (suggestion.children?.length) {
      setMqQuestionMenu(suggestion.id);
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: suggestion.label },
        {
          id: `${Date.now()}-mq-sub`,
          role: "system",
          text: suggestion.prompt,
        },
      ]);
      return;
    }

    if (suggestion.freeText || suggestion.id === "other") {
      setMqQuestionId("other");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: suggestion.label },
        {
          id: `${Date.now()}-mq-other`,
          role: "system",
          text: "Type your question about this medication.",
        },
      ]);
      return;
    }

    const questionText = questionTextForSuggestion(suggestion, mqMedication);
    setMqQuestionId(suggestion.id);
    setMqQuestion(questionText);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: suggestion.label },
    ]);
    advanceMedicationQuestion(questionText, suggestion.id, mqFacts);
  }

  function askAboutDifferentMedication() {
    if (busy || !mqMedication) return;
    setMqMedication(null);
    setMqQuestion("");
    setMqQuestionId(null);
    setMqQuestionMenu("topics");
    setMqFacts({});
    setMqGate(null);
    setGatherStep("mq_medication");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-mq-new-med`,
        role: "system",
        text: MEDICATION_QUESTION_FOLLOW_UP,
      },
    ]);
  }

  function chooseMqGateOption(option) {
    if (busy || gatherStep !== "mq_gate" || !mqGate) return;
    const nextFacts = applyGateAnswer(
      mqFacts,
      mqGate.id,
      option.value,
      mqQuestion,
      mqMedication
    );
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option.label },
    ]);
    setMqFacts(nextFacts);
    advanceMedicationQuestion(mqQuestion, mqQuestionId, nextFacts);
  }

  async function answerMedicationQuestion(medication, questionText, facts) {
    setGatherStep("mq_answering");
    setAsking(true);
    const answerId = `${Date.now()}-mq-answer`;
    setMessages((prev) => [
      ...prev,
      { id: answerId, role: "system", text: "", streaming: true, evidence: [] },
    ]);
    let evidence = [];
    try {
      const full = await streamMedicationQuestion(
        { medication, question: questionText, facts, questionId: mqQuestionId },
        {
          onDelta: (_delta, soFar) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === answerId ? { ...m, text: soFar } : m))
            );
          },
          onDone: (payload) => {
            evidence = evidenceLinksForAction({
              evidence: payload?.evidence || payload?.context?.evidence || [],
              reference_url: payload?.context?.reference_url,
            });
            setMessages((prev) =>
              prev.map((m) => (m.id === answerId ? { ...m, evidence } : m))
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
                  || "I couldn’t find enough label information to answer that safely. "
                    + "A pharmacist or doctor can help with this question.",
                streaming: false,
                evidence,
              }
            : m
        )
      );
      setGatherStep("mq_question");
      setMqQuestionMenu("topics");
      setMqQuestion("");
      setMqQuestionId(null);
      setMqGate(null);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-mq-topics`,
          role: "system",
          text: medicationQuestionAsk(medication),
        },
      ]);
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId ? { ...m, text: err.message, streaming: false } : m
        )
      );
      setGatherStep("mq_question");
      setMqQuestionMenu("topics");
    } finally {
      setAsking(false);
    }
  }

  function addAllergyFromRxNormSuggestion(suggestion) {
    if (busy || gatherStep !== "allergy_other") return;
    const record = buildRxNormAllergyRecord(suggestion, { typedText: input });
    if (!record) return;
    const label = allergyDisplayLabel(record);
    setInput("");
    setAllergySuggestions([]);
    setMedSuggestions([]);
    setActiveSuggestion(0);
    setSelectedOtherAllergyRecords((prev) => mergeAllergyRecords(prev, [record]));
    setSelectedAllergies((prev) => {
      const withoutNkda = prev.filter((item) => {
        const text = allergyDisplayLabel(item).toLowerCase();
        return text !== "no known medication allergies" && text !== "no known drug allergies";
      });
      if (withoutNkda.some((item) => allergyRecordsEqual(item, record))) return withoutNkda;
      return [...withoutNkda, record];
    });
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: label },
      {
        id: `${Date.now()}-allergy-ack`,
        role: "system",
        text: "Got it. Add another allergy, or tap Continue when finished.",
      },
    ]);
  }

  function saveAllergyAsPatientReported() {
    if (busy || gatherStep !== "allergy_other") return;
    const record = buildPatientReportedAllergyRecord(input);
    if (!record) return;
    const label = allergyDisplayLabel(record);
    setInput("");
    setAllergySuggestions([]);
    setMedSuggestions([]);
    setActiveSuggestion(0);
    setSelectedOtherAllergyRecords((prev) => mergeAllergyRecords(prev, [record]));
    setSelectedAllergies((prev) => {
      const withoutNkda = prev.filter((item) => {
        const text = allergyDisplayLabel(item).toLowerCase();
        return text !== "no known medication allergies" && text !== "no known drug allergies";
      });
      if (withoutNkda.some((item) => allergyRecordsEqual(item, record))) return withoutNkda;
      return [...withoutNkda, record];
    });
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `${label} (patient-reported)` },
      {
        id: `${Date.now()}-allergy-ack`,
        role: "system",
        text: "Got it. Add another allergy, or tap Continue when finished.",
      },
    ]);
  }

  /** @deprecated Prefer addAllergyFromRxNormSuggestion — kept for string picks. */
  function addAllergyFromSuggestion(name) {
    addAllergyFromRxNormSuggestion({
      name,
      reported_allergen: name,
      normalized_name: name,
    });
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

    if (gatherStep === "allergy_other") {
      const token = String(next || "").trim();
      setInput(next);
      setActiveSuggestion(0);
      if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
      if (token.length < 1) {
        setAllergySuggestions([]);
        setMedSuggestions([]);
        return;
      }
      const requestId = ++autocompleteRequestRef.current;
      autocompleteTimerRef.current = setTimeout(async () => {
        try {
          const response = await autocompleteAllergyAllergens(token, 8);
          if (requestId !== autocompleteRequestRef.current) return;
          const rows = (response?.suggestions || []).filter(Boolean);
          setAllergySuggestions(rows);
          setMedSuggestions(rows.map((row) => allergyDisplayLabel(row) || row.name));
          setActiveSuggestion(0);
        } catch {
          setAllergySuggestions([]);
          setMedSuggestions([]);
        }
      }, AUTOCOMPLETE_DEBOUNCE_MS);
      return;
    }

    const show = !busy && (
      gatherStep === "intent"
      || gatherStep === "mq_medication"
      || (gatherStep === "mq_gate" && mqGate?.id === "other_medication")
    );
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
    if (allergyAutocomplete) {
      const match = allergySuggestions[activeSuggestion]
        || allergySuggestions.find((row) => allergyDisplayLabel(row) === name)
        || { name, reported_allergen: name, normalized_name: name };
      addAllergyFromRxNormSuggestion(match);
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
    setCaseDraft("");
    setProfileDraft({});
    setMqMedication(null);
    setMqQuestion("");
    setMqQuestionId(null);
    setMqQuestionMenu("topics");
    setMqFacts({});
    setMqGate(null);
    medCatalogRef.current = new Map();
    setError(null);
    if (intent.id === "questions") {
      setGatherStep("mq_medication");
    } else {
      setGatherStep("intent");
    }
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
    if (resumeAfterSectionEdit(nextProfile)) return;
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
    if (resumeAfterSectionEdit(nextProfile)) return;
    completeDemographicIntake(nextProfile);
  }

  function toggleAllergyOption(option) {
    if (busy || gatherStep !== "allergies") return;
    if (option.kind === "nkda") {
      const nextProfile = {
        ...profileDraft,
        allergies: [],
        allergies_reviewed: true,
        allergyDetails: undefined,
      };
      setSelectedAllergies([]);
      setSelectedAllergyOptionIds([]);
      setSelectedOtherAllergyRecords([]);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-user`,
          role: "user",
          text: option.label,
        },
      ]);
      setProfileDraft(nextProfile);
      continueAfterAllergyIntake(nextProfile);
      return;
    }
    if (option.kind === "other") {
      setAllergySuggestions([]);
      setGatherStep("allergy_other");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: option.label },
        {
          id: `${Date.now()}-allergy-other`,
          role: "system",
          text:
            "Search for the medication, then pick a suggestion. "
            + "If it isn’t listed, choose “I can’t find it”.",
        },
      ]);
      return;
    }
    const record = option.kind === "class"
      ? buildLabelDerivedAllergyRecord(option)
      : {
        allergy: option.label,
        source: option.source || "regimen",
        input_method: "label_derived_option",
        concept_id: option.id,
      };
    setSelectedAllergyOptionIds((prev) => (
      prev.includes(option.id)
        ? prev.filter((item) => item !== option.id)
        : [...prev, option.id]
    ));
    setSelectedAllergies((prev) => {
      const exists = prev.some((item) => (
        (typeof item === "string" && item === option.label)
        || (item?.concept_id && item.concept_id === option.id)
        || allergyDisplayLabel(item) === option.label
      ));
      if (exists) {
        return prev.filter((item) => !(
          (typeof item === "string" && item === option.label)
          || (item?.concept_id && item.concept_id === option.id)
          || allergyDisplayLabel(item) === option.label
        ));
      }
      return record ? [...prev, record] : prev;
    });
  }

  function resolveSelectedAllergyRecords() {
    const selected = new Set(selectedAllergyOptionIds);
    const records = [];
    let listOption = null;
    for (const option of allergyChipOptions) {
      if (!selected.has(option.id)) continue;
      if (option.kind === "medication" && option.id === "current_list") {
        listOption = option;
        continue;
      }
      if (option.kind === "class") {
        const record = buildLabelDerivedAllergyRecord(option);
        if (record) records.push(record);
      } else if (option.kind === "medication") {
        records.push({
          allergy: option.label,
          source: option.source || "regimen",
          input_method: "label_derived_option",
          concept_id: option.id,
        });
      }
    }
    const fromOther = selectedOtherAllergyRecords.length
      ? selectedOtherAllergyRecords
      : selectedAllergies.filter((entry) => {
        const label = allergyDisplayLabel(entry);
        return !allergyChipOptions.some((option) => option.label === label);
      });
    return { records: mergeAllergyRecords(records, fromOther), listOption, fromOther };
  }

  function continueAllergySelection() {
    if (busy || (gatherStep !== "allergies" && gatherStep !== "allergy_other")) return;
    // Other path: leftover typed text must not continue without select / can't-find.
    if (gatherStep === "allergy_other" && input.trim() && !selectedOtherAllergyRecords.length) {
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-allergy-gate`,
          role: "system",
          text:
            "Pick a suggestion from the list, or tap “I can’t find it” to save what you typed.",
        },
      ]);
      return;
    }
    if (!selectedAllergyOptionIds.length && !selectedAllergies.length) return;

    const { records, listOption } = resolveSelectedAllergyRecords();
    const displayLabels = records.map((entry) => allergyDisplayLabel(entry)).filter(Boolean);
    let mergedBase = mergeAllergyRecords(profileDraft.allergies || [], records);

    if (listOption) {
      const meds = (listOption.medications || profileDraft.medications || medicationsFromDraft())
        .map((name) => String(name || "").trim())
        .filter(Boolean);
      if (meds.length > 1) {
        setPendingListMedAllergies(mergedBase);
        setSelectedAllergies([]);
        setGatherStep("allergy_list_pick");
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-user`,
            role: "user",
            text: [...displayLabels, listOption.label].filter(Boolean).join(", "),
          },
          {
            id: `${Date.now()}-allergy-list-pick`,
            role: "system",
            text: "Which medication(s) from your list caused a reaction? (Select all that apply.)",
          },
        ]);
        return;
      }
      if (meds.length === 1) {
        mergedBase = mergeAllergyRecords(mergedBase, [{
          allergy: meds[0],
          source: "regimen",
          input_method: "label_derived_option",
          concept_id: allergyRecordKey(meds[0]),
        }]);
      }
    }

    if (!mergedBase.length) return;
    const nextProfile = {
      ...profileDraft,
      allergies: mergedBase,
      allergies_reviewed: true,
    };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: [...displayLabels, ...(listOption ? [listOption.label] : [])]
          .filter(Boolean)
          .join(", ")
          || mergedBase.map((entry) => allergyDisplayLabel(entry)).join(", "),
      },
    ]);
    setSelectedOtherAllergyRecords([]);
    setAllergySuggestions([]);
    setProfileDraft(nextProfile);
    beginAllergyReactionStep(nextProfile);
  }

  function toggleListMedAllergy(name) {
    if (busy || gatherStep !== "allergy_list_pick") return;
    setSelectedAllergies((prev) => {
      const exists = prev.some((item) => allergyDisplayLabel(item) === name);
      if (exists) {
        return prev.filter((item) => allergyDisplayLabel(item) !== name);
      }
      return [...prev, {
        allergy: name,
        source: "regimen",
        input_method: "label_derived_option",
        concept_id: allergyRecordKey(name),
      }];
    });
  }

  function continueListMedAllergyPick() {
    if (busy || gatherStep !== "allergy_list_pick" || !selectedAllergies.length) return;
    const merged = mergeAllergyRecords(pendingListMedAllergies || [], selectedAllergies);
    const nextProfile = {
      ...profileDraft,
      allergies: merged,
      allergies_reviewed: true,
    };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: selectedAllergies.map((item) => allergyDisplayLabel(item)).join(", "),
      },
    ]);
    setPendingListMedAllergies([]);
    setProfileDraft(nextProfile);
    beginAllergyReactionStep(nextProfile);
  }

  function toggleReactionOption(label) {
    if (busy || gatherStep !== "allergy_reaction") return;
    setSelectedReactions((prev) => (
      prev.includes(label) ? prev.filter((item) => item !== label) : [...prev, label]
    ));
  }

  function continueReactionSelection() {
    if (busy || gatherStep !== "allergy_reaction" || !selectedReactions.length) return;
    const details = {
      ...(profileDraft.allergyDetails || {}),
      reactions: selectedReactions,
    };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: selectedReactions.join(", "),
      },
    ]);
    const nextProfile = { ...profileDraft, allergyDetails: details };
    setProfileDraft(nextProfile);

    if (selectedReactions.includes("Other")) {
      setGatherStep("allergy_reaction_other");
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-reaction-other`,
          role: "system",
          text: "Please describe your reaction.",
        },
      ]);
      return;
    }

    beginAllergyTimingStep(nextProfile);
  }

  function beginAllergyTimingStep(profile) {
    setGatherStep("allergy_timing");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-allergy-timing`,
        role: "system",
        text: allergyTimingPrompt(),
      },
    ]);
    setProfileDraft(profile);
  }

  function chooseAllergyTiming(option) {
    if (busy || gatherStep !== "allergy_timing") return;
    const details = {
      ...(profileDraft.allergyDetails || {}),
      timing: option,
    };
    const nextProfile = { ...profileDraft, allergyDetails: details };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option },
    ]);
    setProfileDraft(nextProfile);
    setSelectedEmergency([]);
    setGatherStep("allergy_emergency");
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-allergy-emergency`,
        role: "system",
        text: allergyEmergencyPrompt(),
      },
    ]);
  }

  function toggleEmergencyOption(label) {
    if (busy || gatherStep !== "allergy_emergency") return;
    if (label === "No emergency treatment") {
      setSelectedEmergency(["No emergency treatment"]);
      return;
    }
    setSelectedEmergency((prev) => {
      const withoutNone = prev.filter((item) => item !== "No emergency treatment");
      return withoutNone.includes(label)
        ? withoutNone.filter((item) => item !== label)
        : [...withoutNone, label];
    });
  }

  function continueEmergencySelection() {
    if (busy || gatherStep !== "allergy_emergency" || !selectedEmergency.length) return;
    const details = {
      ...(profileDraft.allergyDetails || {}),
      emergency: selectedEmergency,
    };
    const nextProfile = { ...profileDraft, allergyDetails: details };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: selectedEmergency.join(", "),
      },
      {
        id: `${Date.now()}-allergy-when`,
        role: "system",
        text: allergyWhenPrompt(),
      },
    ]);
    setProfileDraft(nextProfile);
    setGatherStep("allergy_when");
  }

  function chooseAllergyWhen(option) {
    if (busy || gatherStep !== "allergy_when") return;
    const details = {
      ...(profileDraft.allergyDetails || {}),
      when: option,
    };
    const nextProfile = { ...profileDraft, allergyDetails: details };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option },
      {
        id: `${Date.now()}-allergy-rechallenge`,
        role: "system",
        text: allergyRechallengePrompt(),
      },
    ]);
    setProfileDraft(nextProfile);
    setGatherStep("allergy_rechallenge");
  }

  function chooseAllergyRechallenge(option) {
    if (busy || gatherStep !== "allergy_rechallenge") return;
    const details = {
      ...(profileDraft.allergyDetails || {}),
      rechallenge: option,
    };
    const nextProfile = {
      ...profileDraft,
      allergyDetails: details,
      allergies_reviewed: true,
    };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option },
    ]);
    setProfileDraft(nextProfile);
    if (resumeAfterSectionEdit(nextProfile)) return;
    continueAfterAllergyIntake(nextProfile);
  }

  function chooseLabAction(action) {    if (busy || gatherStep !== "labs") return;
    if (action === "enter") {
      setGatherStep("lab_enter");
      setLabDraft({});
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: "Enter Results" },
        {
          id: `${Date.now()}-lab-enter`,
          role: "system",
          text: "Add any recent results you already have. Leave blank whatever you don’t know.",
        },
      ]);
      return;
    }
    if (action === "upload") {
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: "Upload Lab Report" },
      ]);
      fileRef.current?.click();
      return;
    }
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: "Continue Without Labs" },
    ]);
    const nextProfile = { ...profileDraft, labs: {} };
    if (resumeAfterSectionEdit(nextProfile)) return;
    beginMedFollowUpOrConfirm(nextProfile);
  }

  function saveLabResults() {
    if (busy || gatherStep !== "lab_enter") return;
    const labs = {};
    for (const [key, raw] of Object.entries(labDraft)) {
      const value = parseFloat(raw);
      if (!Number.isNaN(value)) labs[key] = value;
    }
    const nextProfile = { ...profileDraft, labs };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: Object.keys(labs).length
          ? Object.entries(labs).map(([k, v]) => `${k}: ${v}`).join(", ")
          : "No lab values entered",
      },
    ]);
    setProfileDraft(nextProfile);
    if (resumeAfterSectionEdit(nextProfile)) return;
    beginMedFollowUpOrConfirm(nextProfile);
  }

  function answerFollowUp(value) {
    if (busy || gatherStep !== "med_followup" || !currentFollowUp || !currentFollowUpQuestion) return;
    const medName = currentFollowUp.medication;
    const questionId = currentFollowUpQuestion.id;
    const prior = profileDraft.medFollowUps || {};
    const medAnswers = { ...(prior[medName] || {}), [questionId]: value };
    const nextFollowUps = { ...prior, [medName]: medAnswers };
    const nextProfile = { ...profileDraft, medFollowUps: nextFollowUps };

    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: String(value) },
    ]);
    setProfileDraft(nextProfile);
    setInput("");

    const nextQ = followUpQuestionIndex + 1;
    if (nextQ < currentFollowUp.questions.length) {
      setFollowUpQuestionIndex(nextQ);
      const question = currentFollowUp.questions[nextQ];
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-followup-q`,
          role: "system",
          text: question.prompt,
        },
      ]);
      return;
    }

    const nextMed = followUpMedIndex + 1;
    if (nextMed < followUpQueue.length) {
      setFollowUpMedIndex(nextMed);
      setFollowUpQuestionIndex(0);
      const item = followUpQueue[nextMed];
      const question = item.questions[0];
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-followup-med`,
          role: "system",
          text: `${item.medication}\n\n${question.prompt}`,
        },
      ]);
      return;
    }

    beginConfirmStep(nextProfile);
  }

  function editConfirmedSection(section) {
    if (busy || gatherStep !== "confirm") return;
    editReturnToConfirmRef.current = true;
    setError(null);
    setMedSuggestions([]);
    setInput("");

    if (section === "medications") {
      const meds = profileDraft.medications || [];
      setCaseDraft(meds.join("\n"));
      setGatherStep("intent");
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-edit`,
          role: "system",
          text: "Update your medications, then tap Finished entering my medications.",
        },
      ]);
      return;
    }

    if (section === "age") {
      setGatherStep("age");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-edit`, role: "system", text: AGE_FOLLOW_UP },
      ]);
      return;
    }

    if (section === "sex") {
      setGatherStep("sex");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-edit`, role: "system", text: SEX_FOLLOW_UP },
      ]);
      return;
    }

    if (section === "pregnancy") {
      setGatherStep("reproductive");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-edit`, role: "system", text: REPRODUCTIVE_FOLLOW_UP },
      ]);
      return;
    }

    if (section === "allergies") {
      beginAllergyStep(profileDraft);
      setSelectedAllergies(profileDraft.allergies || []);
      return;
    }

    if (section === "labs") {
      beginLabsStep(profileDraft);
      return;
    }

    if (section === "med_details") {
      beginMedFollowUpOrConfirm(profileDraft);
    }
  }

  function finishMedicationList() {
    if (busy || gatherStep !== "intent" || !caseDraft.trim()) return;
    setError(null);
    setMedSuggestions([]);
    const medications = medicationsFromDraft();
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: "Finished entering my medications",
      },
    ]);

    if (editReturnToConfirmRef.current) {
      const nextProfile = { ...profileDraft, medications };
      setCaseDraft(medications.join("\n"));
      setInput("");
      setActiveSuggestion(0);
      resumeAfterSectionEdit(nextProfile);
      return;
    }

    setCaseDraft(medications.join("\n"));
    setInput("");
    setMedSuggestions([]);
    setActiveSuggestion(0);
    beginAllergyStep({ medications });
  }

  return (
    <div className="patient-shell">
      <button className="link-button" onClick={onBack}>← Back</button>
      {intakeProgress?.visible && (
        <IntakeProgress
          label={intakeProgress.label}
          current={intakeProgress.current}
          total={intakeProgress.total}
          percent={intakeProgress.percent}
          detail={intakeProgress.detail}
        />
      )}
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
            {Array.isArray(message.evidence) && message.evidence.length > 0 && (
              <div className="finding-evidence mq-evidence" aria-label="Evidence sources">
                <span className="finding-evidence-label">Evidence</span>
                <ul className="mq-evidence-list">
                  {message.evidence.map((link) => (
                    <li key={link.url} className="mq-evidence-item">
                      <a
                        className="finding-evidence-link"
                        href={link.url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {link.label} ↗
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {message.analysis && (
              <PatientFindingCards
                analysis={message.analysis}
                asking={asking}
                onAskQuestion={(question) => {
                  if (asking || busy) return;
                  setMessages((prev) => [
                    ...prev,
                    { id: `${Date.now()}-user`, role: "user", text: question },
                  ]);
                  askAboutReview(question);
                }}
              />
            )}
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

        {showMqTopics && (
          <div className="mq-question-nav">
            {mqOnTopicScreen && (
              <button
                type="button"
                className="mq-question-back"
                disabled={busy}
                onClick={returnToMedicationQuestionTopics}
              >
                ← All topics
              </button>
            )}
            <div
              className={`intent-prompts${mqOnTopicScreen ? "" : " intent-prompts--topics"}`}
              role="group"
              aria-label="Medication question topics"
            >
              {mqQuestionChoices.map((suggestion) => (
                <button
                  key={suggestion.id}
                  type="button"
                  className={`intent-prompt${suggestion.description ? " intent-prompt--topic" : ""}${suggestion.id === "other" ? " intent-prompt--own" : ""}`}
                  disabled={busy}
                  onClick={() => chooseMedicationQuestion(suggestion)}
                >
                  <span className="intent-prompt-title">{suggestion.label}</span>
                  {suggestion.description && (
                    <span className="intent-prompt-desc">{suggestion.description}</span>
                  )}
                </button>
              ))}
            </div>
            {mqQuestionMenu === "topics" && (
              <div
                className="intent-prompts mq-different-med"
                role="group"
                aria-label="Ask about a different medication"
              >
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={askAboutDifferentMedication}
                >
                  Ask about a different medication
                </button>
              </div>
            )}
          </div>
        )}

        {showMqGate && (
          <div className="mq-question-nav">
            <button
              type="button"
              className="mq-question-back"
              disabled={busy}
              onClick={returnToMedicationQuestionTopics}
            >
              ← All topics
            </button>
            {mqGate?.options?.length > 0 && (
              <div className="intent-prompts" role="group" aria-label="Follow-up detail">
                {mqGate.options.map((option) => (
                  <button
                    key={option.id}
                    type="button"
                    className="intent-prompt"
                    disabled={busy}
                    onClick={() => chooseMqGateOption(option)}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            )}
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

        {showAllergyPrompts && (
          <>
            <div className="intent-prompts" role="group" aria-label="Medication allergies">
              {allergyOptions.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={
                    selectedAllergyOptionIds.includes(option.id)
                      || (option.kind !== "nkda" && option.kind !== "other"
                        && selectedAllergies.some((item) => (
                          allergyDisplayLabel(item) === option.label
                          || item?.concept_id === option.id
                        )))
                      ? "intent-prompt intent-prompt--selected"
                      : "intent-prompt"
                  }
                  disabled={busy}
                  onClick={() => toggleAllergyOption(option)}
                >
                  {option.label}
                </button>
              ))}
            </div>
            {selectedAllergyOptionIds.some((id) => id !== "nkda" && id !== "other") && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={continueAllergySelection}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {showAllergyListPick && (
          <>
            <div className="intent-prompts" role="group" aria-label="Which list medications">
              {(profileDraft.medications || medicationsFromDraft()).map((name) => (
                <button
                  key={name}
                  type="button"
                  className={
                    selectedAllergies.some((item) => allergyDisplayLabel(item) === name)
                      ? "intent-prompt intent-prompt--selected"
                      : "intent-prompt"
                  }
                  disabled={busy}
                  onClick={() => toggleListMedAllergy(name)}
                >
                  {name}
                </button>
              ))}
            </div>
            {selectedAllergies.length > 0 && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={continueListMedAllergyPick}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {gatherStep === "allergy_other" && (
          <>
            {Boolean(input.trim()) && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={saveAllergyAsPatientReported}
                >
                  I can’t find it — save as patient-reported text
                </button>
              </div>
            )}
            {selectedOtherAllergyRecords.length > 0 && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy || Boolean(input.trim())}
                  onClick={continueAllergySelection}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {showAllergyReactionPrompts && (
          <>
            <div className="intent-prompts" role="group" aria-label="Allergy reaction">
              {allergyReactionOptions.map((label) => (
                <button
                  key={label}
                  type="button"
                  className={
                    selectedReactions.includes(label)
                      ? "intent-prompt intent-prompt--selected"
                      : "intent-prompt"
                  }
                  disabled={busy}
                  onClick={() => toggleReactionOption(label)}
                >
                  {label}
                </button>
              ))}
            </div>
            {selectedReactions.length > 0 && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={continueReactionSelection}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {showAllergyTimingPrompts && (
          <div className="intent-prompts" role="group" aria-label="Reaction timing">
            {ALLERGY_REACTION_TIMING_OPTIONS.map((option) => (
              <button
                key={option}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseAllergyTiming(option)}
              >
                {option}
              </button>
            ))}
          </div>
        )}

        {showAllergyEmergencyPrompts && (
          <>
            <div className="intent-prompts" role="group" aria-label="Emergency treatment">
              {ALLERGY_EMERGENCY_OPTIONS.map((option) => (
                <button
                  key={option}
                  type="button"
                  className={
                    selectedEmergency.includes(option)
                      ? "intent-prompt intent-prompt--selected"
                      : "intent-prompt"
                  }
                  disabled={busy}
                  onClick={() => toggleEmergencyOption(option)}
                >
                  {option}
                </button>
              ))}
            </div>
            {selectedEmergency.length > 0 && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={continueEmergencySelection}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {showAllergyWhenPrompts && (
          <div className="intent-prompts" role="group" aria-label="When reaction occurred">
            {ALLERGY_WHEN_OPTIONS.map((option) => (
              <button
                key={option}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseAllergyWhen(option)}
              >
                {option}
              </button>
            ))}
          </div>
        )}

        {showAllergyRechallengePrompts && (
          <div className="intent-prompts" role="group" aria-label="Rechallenge">
            {ALLERGY_RECHALLENGE_OPTIONS.map((option) => (
              <button
                key={option}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseAllergyRechallenge(option)}
              >
                {option}
              </button>
            ))}
          </div>
        )}

        {showLabPrompts && (
          <div className="intent-prompts" role="group" aria-label="Lab results">
            <button type="button" className="intent-prompt" disabled={busy} onClick={() => chooseLabAction("enter")}>
              Enter Results
            </button>
            <button type="button" className="intent-prompt" disabled={busy} onClick={() => chooseLabAction("upload")}>
              Upload Lab Report
            </button>
            <button type="button" className="intent-prompt" disabled={busy} onClick={() => chooseLabAction("skip")}>
              Continue Without Labs
            </button>
          </div>
        )}

        {showLabEnter && (
          <div className="lab-enter-form">
            <p className="lab-enter-hint">
              Add any recent results you already have. Leave blank whatever you don’t know.
            </p>
            {flattenLabFields(labPanels).map((field) => (
              <label key={field.key} className="lab-enter-field">
                <span>
                  {field.label}
                  {field.unit ? ` (${field.unit})` : ""}
                </span>
                {field.why && <span className="lab-enter-why muted">{field.why}</span>}
                <input
                  type="number"
                  step="any"
                  inputMode="decimal"
                  value={labDraft[field.key] || ""}
                  onChange={(e) => setLabDraft((prev) => ({ ...prev, [field.key]: e.target.value }))}
                  placeholder={field.label}
                />
              </label>
            ))}
            <button type="button" className="primary-button" disabled={busy} onClick={saveLabResults}>
              Save lab results
            </button>
          </div>
        )}

        {showMedFollowUp && currentFollowUpQuestion?.options && (
          <div className="intent-prompts" role="group" aria-label="Medication follow-up">
            {currentFollowUpQuestion.options.map((option) => (
              <button
                key={option}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => answerFollowUp(option)}
              >
                {option}
              </button>
            ))}
          </div>
        )}

        {showMedFollowUp && currentFollowUpQuestion?.type === "date" && (
          <div className="lab-enter-form" role="group" aria-label="Start date">
            <label className="lab-enter-field">
              <span>Pick a start date</span>
              <input
                type="date"
                max={new Date().toISOString().slice(0, 10)}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={busy}
              />
            </label>
            <button
              type="button"
              className="primary-button"
              disabled={busy || !input.trim()}
              onClick={() => {
                const iso = input.trim();
                const parsed = new Date(`${iso}T00:00:00`);
                const label = Number.isNaN(parsed.getTime())
                  ? iso
                  : parsed.toLocaleDateString(undefined, {
                    year: "numeric",
                    month: "long",
                    day: "numeric",
                  });
                answerFollowUp(label);
              }}
            >
              Continue
            </button>
          </div>
        )}

        {showConfirm && (
          <PatientConfirmSummary
            profile={profileDraft}
            confirming={running}
            disabled={busy}
            onEditSection={editConfirmedSection}
            onConfirm={() => runConfirmed(profileDraft)}
          />
        )}

        {showReviewing && <ReviewProgress completedCount={reviewTick} />}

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
            if (gatherStep === "intent" || gatherStep === "mq_medication" || mqOtherMedGate) {
              if (medSuggestions[activeSuggestion]) {
                addPickedMedication(medSuggestions[activeSuggestion]);
              }
              return;
            }
            if (gatherStep === "allergy_other") {
              if (allergySuggestions[activeSuggestion]) {
                addAllergyFromRxNormSuggestion(allergySuggestions[activeSuggestion]);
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
              if ((gatherStep === "intent" || gatherStep === "mq_medication" || mqOtherMedGate || gatherStep === "allergy_other") && medSuggestions.length > 0) {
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
                  if (gatherStep === "allergy_other") {
                    if (allergySuggestions[activeSuggestion]) {
                      addAllergyFromRxNormSuggestion(allergySuggestions[activeSuggestion]);
                    }
                  } else {
                    addPickedMedication(medSuggestions[activeSuggestion]);
                  }
                  return;
                }
                if (e.key === "Escape") {
                  setMedSuggestions([]);
                  setAllergySuggestions([]);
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
                if (gatherStep === "intent" || gatherStep === "mq_medication" || mqOtherMedGate || gatherStep === "allergy_other") return;
                setMedSuggestions([]);
                submitText(input);
              }
            }}
            placeholder={
              latestAnalysis
                ? "Ask a follow-up, or update your medicines…"
                : gatherStep === "allergy_other"
                  ? "Type to search, then pick a suggestion…"
                  : gatherStep === "allergy_reaction_other"
                    ? "Describe your reaction…"
                  : gatherStep === "mq_question"
                    ? "Or type your own question…"
                  : mqOtherMedGate
                    ? "Type to search, then pick a medication…"
                  : gatherStep === "mq_gate" && mqGate?.freeText
                    ? (mqGate.placeholder || "Type your answer…")
                  : gatherStep === "mq_gate" || gatherStep === "mq_answering"
                    ? "Choose an option above…"
                  : choiceStep || gatherStep === "lab_enter" || gatherStep === "reviewing"
                    ? "Choose an option above…"
                    : gatherStep === "intent" || gatherStep === "mq_medication"
                      ? "Type to search, then pick a medication…"
                      : gatherStep === "age"
                        ? AGE_PLACEHOLDER
                        : helpIntent
                          ? "Type your reply…"
                          : "Or describe what you need…"
            }
            disabled={
              busy
              || gatherStep === "lab_enter"
              || gatherStep === "reviewing"
              || gatherStep === "mq_answering"
              || (gatherStep === "mq_gate" && !mqGate?.freeText)
              || choiceStep
            }
          />
          <button
            className="primary-button"
            type="submit"
            disabled={
              busy
              || gatherStep === "lab_enter"
              || gatherStep === "reviewing"
              || gatherStep === "mq_answering"
              || (gatherStep === "mq_gate" && !mqGate?.freeText)
              || choiceStep
              || (gatherStep === "intent" || gatherStep === "mq_medication" || mqOtherMedGate || gatherStep === "allergy_other"
                ? medSuggestions.length === 0
                : gatherStep === "age"
                  ? !input.trim() || parsePositiveAge(input) == null
                  : gatherStep === "allergy_reaction_other"
                    ? !input.trim()
                    : !input.trim())
            }
          >            {extracting ? "…" : running ? "…" : asking ? "…" : "Send"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default PatientHome;
