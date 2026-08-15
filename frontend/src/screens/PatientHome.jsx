import { useCallback, useEffect, useRef, useState } from "react";
import {
  analyzeFile,
  analyzeManual,
  autocompleteAllergyAllergens,
  autocompleteMedications,
  evaluateAdaptiveIntake,
  fetchAllergyOptions,
  fetchPatientSubmissionMessages,
  listPatientSubmissions,
  downloadPatientCompletionPdf,
  sendPatientSubmissionMessage,
  streamAssistant,
  streamMedicationQuestion,
  submitPatientReviewToClinician,
} from "../api";
import IntakeProgress from "../components/IntakeProgress";
import PatientConfirmSummary from "../components/PatientConfirmSummary";
import PatientFindingCards from "../components/PatientFindingCards";
import PatientReviewSaveActions from "../components/PatientReviewSaveActions";
import SaveReviewPrompt from "../components/SaveReviewPrompt";
import PatientClinicianShare from "../components/PatientClinicianShare";
import SubmissionConversation from "../components/SubmissionConversation";
import CostIntakeFlow from "../components/CostIntakeFlow";
import { medicationNamesFromCostProfile } from "../lib/costIntakeForm";
import MedicationQuestionFlow from "../components/MedicationQuestionFlow";
import ReviewIntakeFlow from "../components/ReviewIntakeFlow";
import SideEffectIntakeFlow from "../components/SideEffectIntakeFlow";
import ReviewProgress, { REVIEW_STEPS } from "../components/ReviewProgress";
import {
  ALLERGY_PROMPT,
  CONFIRM_PROMPT,
  LAB_PROMPT,
  MED_FOLLOWUP_INTRO,
  PATIENT_FOLLOWUP_KEY,
  adaptiveIntakePayload,
  allergyDisplayLabel,
  allergyRecordKey,
  allergyRecordsEqual,
  annotateAllergiesForAnalysis,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  flattenLabFields,
  followUpQuestionMessage,
  labWhyForKey,
  mergeAllergyRecords,
  normalizeAllergyOptions,
  nextAskableFollowUpIndex,
  enrichFollowUpAnswer,
  PICK_EXACT_DATE,
  recommendAllergyOptions,
  ensureCommonAllergyOptions,
  recommendAllergyReactionOptions,
  applyLabDraftToProfile,
  labPanelsNeedWeight,
  labsWithoutWeight,
  profileWeightKg,
} from "../lib/adaptiveIntake";
import {
  createFormNotice,
  insertMessageAfterIntake,
  intakeFromExtracted,
  looksLikeCaseUpdate,
} from "../lib/conversation";
import { evidenceLinksForAction } from "../lib/evidenceLinks";
import { askAnswerEvidenceLinks } from "../lib/patientAskCards";
import { isPatientComposerLocked, COMPOSER_CHIP_STEPS } from "../lib/patientComposerLock";
import { computePatientIntakeProgress } from "../lib/patientIntakeProgress";
import {
  applyReproductiveIntakeSkipProfile,
  pregnancyIntakeApplicable,
} from "../lib/pregnancyIntake";
import { enrichAnalysisWithIntake } from "../lib/patientReviewPresentation";
import { patientFacingError } from "../lib/patientFacingError";
import {
  choicesForMedicationQuestionMenu,
  classifyMedicationQuestion,
  medicationQuestionAsk,
  MEDICATION_QUESTION_FOLLOW_UP,
  questionTextForSuggestion,
  resolveMedicationQuestionId,
  isReviewMetaFollowUpQuestion,
  applyGateAnswer,
  extractOtherMedicationFromQuestion,
  requiredGatesForMedicationQuestion,
} from "../lib/medicationQuestion";
import {
  SIDE_EFFECT_QUESTION_ID,
} from "../lib/sideEffectFlow";
import {
  currentMedToken,
  filterMedicationsPreservingOrder,
  medicationSuggestionLimit,
  medicationSuggestionsFromApiResponse,
  rememberMedicationNames,
  suggestionDisplay,
  suggestionName,
} from "../lib/medAutocomplete";
import { patientCaseDefaultName, patientCaseLabel, isPatientCaseOpenable, compactMessagesForPatientCaseSave } from "../lib/patientCases";
import { segmentMedicationMentions } from "../lib/medicationAnswerTags";
import "../styles/clinical-mission-control.css";

const AUTOCOMPLETE_DEBOUNCE_MS = 180;
const SAVED_REVIEW_LEAD = "Here is your saved medication review.";

function patientSubmissionStatus(status) {
  return ({
    submitted: "Sent",
    viewed: "Viewed",
    accepted: "Accepted · reviewing",
    declined: "Declined",
    completed: "Completed",
  })[status] || "Sent";
}
const HELP_INTENTS = [
  {
    id: "review_all",
    icon: "✓",
    label: "Review all of my medications",
    description: "A comprehensive safety review with a clear summary.",
    followUp:
      "Let’s review your medications together.\n\n"
      + "Fill in the form below — search and pick each medication, or upload photos of your "
      + "prescription bottles or a PDF of your list.",
  },
  {
    id: "questions",
    icon: "?",
    label: "I have questions about a medication",
    description: "Get clear answers about dosing, interactions, and what to expect.",
    followUp:
      "Fill in the form below — search and pick the medication, then choose what you’d like to know.",
  },
  {
    id: "side_effect",
    icon: "!",
    label: "I'm experiencing a side effect",
    description: "Understand what you are noticing and when to seek help.",
    followUp:
      "Fill in the form below — which medicine, what you’re noticing, and when it started.",
  },
  {
    id: "new_med",
    icon: "+",
    label: "I recently started a new medication",
    description: "Check how a new prescription fits with your current medicines.",
    followUp:
      "Fill in the form below — pick the medicine you recently started, then any other medicines "
      + "you take so we can check how it fits with the rest of your regimen.",
  },
  {
    id: "lower_cost",
    icon: "$",
    label: "I'm looking for a lower-cost medication or alternative",
    description: "Explore practical lower-cost options and alternatives.",
    followUp:
      "Fill in the form below — search and pick the medicines you hope to lower the cost of or replace.",
  },
];

/** Intents that use progressive form-card intake (not chat gather chips). */
const FORM_INTENTS = new Set([
  "review_all",
  "questions",
  "side_effect",
  "new_med",
  "lower_cost",
]);

const NEW_MED_OTHERS_FOLLOW_UP =
  "Got it. Now add any other medicines you take (search and pick each one), "
  + "then tap Finished entering my medications so we can check the new one with the rest of your regimen.";

const COST_AFTER_OPTIONS = [
  { id: "review_all", label: "Review all of my medications for safety too" },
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

const OB_CARE_FOLLOW_UP =
  "Are you currently under the care of an obstetrician (OB/GYN)?";
const OB_CARE_OPTIONS = [
  { id: "yes", label: "Yes" },
  { id: "no", label: "No" },
  { id: "not_sure", label: "Not sure" },
];

const DEMOGRAPHIC_STEPS = new Set(["sex", "reproductive", "ob_care"]);
/** Steps where option chips drive the answer — composer must stay locked. */
const CHOICE_STEPS = COMPOSER_CHIP_STEPS;
const ALLERGY_DETAIL_FOLLOWUP_IDS = new Set([
  "allergy_reaction",
  "allergy_timing",
  "allergy_emergency",
  "allergy_when",
  "allergy_rechallenge",
  "allergy_reaction_other",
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

/** Skip empty / in-flight streaming bubbles from the provider printout. */
function messageSkipsPrint(message) {
  if (!message || message.streaming) return true;
  if (message.kind === "review_form" || message.kind === "intake_form") return true;
  const hasText = Boolean(String(message.text || "").trim());
  const hasAnalysis = Boolean(message.analysis);
  const hasEvidence = Array.isArray(message.evidence) && message.evidence.length > 0;
  return !hasText && !hasAnalysis && !hasEvidence;
}

function appendReviewFormAnchor(messages) {
  if ((messages || []).some((message) => message?.kind === "review_form")) {
    return messages;
  }
  return [
    ...(messages || []),
    {
      id: `${Date.now()}-review-form`,
      role: "system",
      kind: "review_form",
    },
  ];
}

/** Thread anchor for progressive forms on non–review_all intents. */
function appendIntakeFormAnchor(messages, formIntent) {
  if ((messages || []).some(
    (message) => message?.kind === "intake_form" && message?.formIntent === formIntent
  )) {
    return messages;
  }
  return [
    ...(messages || []),
    {
      id: `${Date.now()}-intake-form`,
      role: "system",
      kind: "intake_form",
      formIntent,
    },
  ];
}

function formatPrintDate(date = new Date()) {
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

function intakeProgressTitleForIntent(helpIntent) {
  switch (helpIntent) {
    case "questions":
      return "Medication question";
    case "side_effect":
      return "Side effect check";
    case "new_med":
      return "New medication review";
    case "lower_cost":
      return "Lower-cost options";
    case "review_all":
    default:
      return "Medication review";
  }
}

/** Print handout title — keep review_all wording; specialize other intents. */
function printTitleForIntent(helpIntent) {
  switch (helpIntent) {
    case "questions":
      return "Medication question";
    case "side_effect":
      return "Side effect notes";
    case "new_med":
      return "New medication review";
    case "lower_cost":
      return "Lower-cost medication options";
    case "review_all":
    default:
      return "Patient medication review";
  }
}

function printReportSectionTitle(findingsVariant) {
  if (findingsVariant === "cost") return "Cost findings";
  if (findingsVariant === "new_med") return "New medication review";
  return "Medication review report";
}

function printAnswerSectionTitle(helpIntent) {
  return helpIntent === "side_effect" ? "Side effect answer" : "Medication answer";
}

function formatSavedReviewWhen(iso) {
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

function hydratePatientCase(savedCase) {
  if (savedCase.sessionType === "qa") {
    const profile = savedCase.intakeProfile || {};
    const medication = savedCase.qaMeta?.medication || null;
    const isSideEffect = savedCase.helpIntent === "side_effect";
    return {
      caseId: savedCase.id,
      latestAnalysis: null,
      caseSaved: true,
      savedReviewName: savedCase.name,
      helpIntent: savedCase.helpIntent || null,
      profileDraft: profile,
      gatherStep: "form_intake",
      messages: savedCase.messages?.length
        ? savedCase.messages
        : [{ id: "welcome", role: "system", text: "How can I help you today?" }],
      askSessionDone: true,
      mqMedication: isSideEffect ? null : medication,
      seMedication: isSideEffect ? medication : null,
      mqQuestionId: savedCase.qaMeta?.questionId || null,
    };
  }

  const analysis = savedCase.report;
  const findingsVariant = savedCase.findingsVariant || "full";
  const profile = savedCase.intakeProfile || analysis?.intakeProfile || {};
  const savedMessages = Array.isArray(savedCase.messages) && savedCase.messages.length > 0
    ? savedCase.messages
    : null;
  return {
    caseId: savedCase.id,
    latestAnalysis: analysis,
    caseSaved: !savedCase.pendingSave,
    savedReviewName: savedCase.name,
    helpIntent: savedCase.helpIntent || null,
    findingsVariant,
    profileDraft: profile,
    gatherStep: null,
    messages: savedMessages || [
      { id: "welcome", role: "system", text: "How can I help you today?" },
      {
        id: `${savedCase.id}-analysis`,
        role: "system",
        text: SAVED_REVIEW_LEAD,
        analysis,
        findingsVariant,
      },
    ],
  };
}

function latestAskAnswerMessage(messageList) {
  return [...messageList].reverse().find(
    (message) => message.kind === "ask_answer" && !message.streaming && message.text
  );
}

function messagesForPatientCaseSave(messageList) {
  return compactMessagesForPatientCaseSave(messageList);
}

function PatientHome({
  patientSession = null,
  initialCase = null,
  savedReviews = [],
  onDeleteSavedReview,
  onSaveReview,
  onOpenSavedReview,
  onCreateAccountToSave,
  onSignInToSave,
  onRequireSignIn,
  onNewReview,
  onBack,
  onAnalyzed,
  showBack = true,
}) {
  const hydrated = initialCase ? hydratePatientCase(initialCase) : null;
  const [messages, setMessages] = useState(hydrated?.messages || [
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
  const [latestAnalysis, setLatestAnalysis] = useState(hydrated?.latestAnalysis || null);
  const [error, setError] = useState(null);
  const [helpIntent, setHelpIntent] = useState(hydrated?.helpIntent || null);
  const [gatherStep, setGatherStep] = useState(hydrated?.gatherStep || null);
  const [mqMedication, setMqMedication] = useState(hydrated?.mqMedication || null);
  const [mqQuestion, setMqQuestion] = useState("");
  const [mqQuestionId, setMqQuestionId] = useState(null);
  const [mqQuestionMenu, setMqQuestionMenu] = useState("topics");
  const [mqFacts, setMqFacts] = useState({});
  const [mqGate, setMqGate] = useState(null);
  const [seMedication, setSeMedication] = useState(hydrated?.seMedication || null);
  const [caseDraft, setCaseDraft] = useState("");
  const [profileDraft, setProfileDraft] = useState(hydrated?.profileDraft || {});
  const [caseId, setCaseId] = useState(hydrated?.caseId || null);
  const [reviewSaved, setReviewSaved] = useState(Boolean(hydrated?.caseSaved));
  const [savedReviewName, setSavedReviewName] = useState(hydrated?.savedReviewName || "");
  const [saveNaming, setSaveNaming] = useState(false);
  const [saveNameDraft, setSaveNameDraft] = useState("");
  const [saveNotice, setSaveNotice] = useState(null);
  const [accountSavePrompt, setAccountSavePrompt] = useState(false);
  const [patientView, setPatientView] = useState("dashboard");
  const [showGuestSavePrompt, setShowGuestSavePrompt] = useState(false);
  const [submissionUpdates, setSubmissionUpdates] = useState([]);
  const [submissionUpdatesLoading, setSubmissionUpdatesLoading] = useState(false);
  const [submissionUpdatesError, setSubmissionUpdatesError] = useState(null);
  const [activeSubmissionId, setActiveSubmissionId] = useState(null);
  const [expandedReportId, setExpandedReportId] = useState(null);
  const [selectedAllergies, setSelectedAllergies] = useState([]);
  const [selectedReactions, setSelectedReactions] = useState([]);
  const [allergyReactionOptions, setAllergyReactionOptions] = useState([]);
  const [followUpNeedsOtherText, setFollowUpNeedsOtherText] = useState(false);
  const [followUpNeedsExactDate, setFollowUpNeedsExactDate] = useState(false);
  const [selectedFollowUpMulti, setSelectedFollowUpMulti] = useState([]);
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
  /** True after mq/se form path produces an answer (composer useful for follow-ups). */
  const [askSessionDone, setAskSessionDone] = useState(Boolean(hydrated?.askSessionDone));
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const autocompleteTimerRef = useRef(null);
  const autocompleteRequestRef = useRef(0);
  const suggestionsListRef = useRef(null);
  const medCatalogRef = useRef(new Map());
  const editReturnToConfirmRef = useRef(false);
  const reviewFlowRef = useRef(null);
  const autocompleteTimer = useRef(null);
  const autocompleteRequest = useRef(0);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, error, running, asking, gatherStep, reviewTick]);

  useEffect(() => {
    if (!patientSession) return;
    let cancelled = false;
    setSubmissionUpdatesLoading(true);
    setSubmissionUpdatesError(null);
    listPatientSubmissions(patientSession?.sessionToken)
      .then((result) => {
        if (!cancelled) {
          setSubmissionUpdates(Array.isArray(result?.submissions) ? result.submissions : []);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setSubmissionUpdatesError(err?.message || "Could not load your Inbox.");
        }
      })
      .finally(() => {
        if (!cancelled) setSubmissionUpdatesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [patientSession, patientView]);

  function latestSubmissionForReview(reviewId) {
    return submissionUpdates.find((submission) => submission.patientReviewId === reviewId) || null;
  }

  const loadPatientMessages = useCallback(
    (submissionId) => fetchPatientSubmissionMessages(
      submissionId,
      patientSession?.sessionToken,
    ),
    [patientSession?.sessionToken],
  );

  const sendPatientMessage = useCallback(
    (submissionId, body) => sendPatientSubmissionMessage(
      submissionId,
      body,
      patientSession?.sessionToken,
    ),
    [patientSession?.sessionToken],
  );

  function markReviewDirty() {
    setReviewSaved(false);
    setSaveNotice(null);
    setSaveNaming(false);
    setAccountSavePrompt(false);
  }

  function currentReviewSavePayload() {
    const id = caseId || `review-${Date.now()}`;
    const profile = latestAnalysis?.intakeProfile || profileDraft || null;
    if (latestAnalysis) {
      const activeMessage = [...messages].reverse().find((message) => message.analysis);
      return {
        id,
        analysis: latestAnalysis,
        intakeProfile: profile,
        name: savedReviewName || patientCaseLabel(latestAnalysis, profile),
        helpIntent,
        findingsVariant: activeMessage?.findingsVariant || "full",
        messages: messagesForPatientCaseSave(messages),
      };
    }

    const answer = latestAskAnswerMessage(messages);
    if (!answer) return null;
    return {
      id,
      name: savedReviewName || patientCaseDefaultName({
        helpIntent,
        medication: mqMedication || seMedication,
        profile,
      }),
      helpIntent,
      sessionType: "qa",
      messages: messagesForPatientCaseSave(messages),
      intakeProfile: profile,
      qaMeta: {
        medication: mqMedication || seMedication || null,
        questionId: mqQuestionId || (helpIntent === "side_effect" ? SIDE_EFFECT_QUESTION_ID : null),
      },
    };
  }

  function openGuestAccountPrompt() {
    if (!currentReviewSavePayload()) return;
    setAccountSavePrompt(true);
  }

  function continueGuestSave(callback) {
    setAccountSavePrompt(false);
    const payload = currentReviewSavePayload();
    if (payload && !caseId) setCaseId(payload.id);
    if (typeof callback === "function") {
      callback(payload || null);
      return;
    }
    onRequireSignIn?.();
  }

  function openSaveNaming() {
    // Guests can name + save locally; account is only required to sync / send to a clinician.
    if (!onSaveReview && !onCreateAccountToSave) return;
    if (!onSaveReview) {
      openGuestAccountPrompt();
      return;
    }
    const profile = latestAnalysis?.intakeProfile || profileDraft || null;
    if (latestAnalysis) {
      setSaveNameDraft(savedReviewName || patientCaseLabel(latestAnalysis, profile));
    } else {
      const answer = latestAskAnswerMessage(messages);
      if (!answer) return;
      setSaveNameDraft(savedReviewName || patientCaseDefaultName({
        helpIntent,
        medication: mqMedication || seMedication,
        profile,
      }));
    }
    setSaveNaming(true);
    setAccountSavePrompt(false);
  }

  function cancelSaveNaming() {
    setSaveNaming(false);
    setSaveNameDraft(savedReviewName || "");
  }

  function handleDeleteSavedReview(entry, event) {
    event?.stopPropagation?.();
    event?.preventDefault?.();
    onDeleteSavedReview?.(entry);
    if (entry.id === caseId) {
      onNewReview?.();
    }
  }

  async function confirmSaveReview() {
    if (!onSaveReview) return;
    const name = saveNameDraft.trim();
    if (!name) return;
    const id = caseId || `review-${Date.now()}`;
    if (!caseId) setCaseId(id);

    if (latestAnalysis) {
      const profile = latestAnalysis.intakeProfile || profileDraft || null;
      const activeMessage = [...messages].reverse().find((message) => message.analysis);
      const entry = await onSaveReview({
        id,
        analysis: latestAnalysis,
        intakeProfile: profile,
        name,
        helpIntent,
        findingsVariant: activeMessage?.findingsVariant || "full",
      });
      if (!entry) {
        setSaveNotice("Could not save this review. Try again in a moment.");
        return;
      }
      setSavedReviewName(entry.name || name);
      setReviewSaved(true);
      setSaveNaming(false);
      setSaveNotice(`Saved “${entry.name || name}”.`);
      if (!patientSession) setShowGuestSavePrompt(true);
      return;
    }

    const answer = latestAskAnswerMessage(messages);
    if (!answer) return;
    const profile = profileDraft || null;
    const entry = await onSaveReview({
      id,
      name,
      helpIntent,
      sessionType: "qa",
      messages: messagesForPatientCaseSave(messages),
      intakeProfile: profile,
      qaMeta: {
        medication: mqMedication || seMedication || null,
        questionId: mqQuestionId || (helpIntent === "side_effect" ? SIDE_EFFECT_QUESTION_ID : null),
      },
    });
    if (!entry) {
      setSaveNotice("Could not save this review. Try again in a moment.");
      return;
    }
    setSavedReviewName(entry.name || name);
    setReviewSaved(true);
    setSaveNaming(false);
    setSaveNotice(`Saved “${entry.name || name}”.`);
    if (!patientSession) setShowGuestSavePrompt(true);
  }

  async function submitLatestReviewToClinician({ clinicianId, consent }) {
    if (!patientSession?.sessionToken || !onSaveReview || !latestAnalysis) {
      throw new Error("Sign in and complete a medication review before sending it.");
    }
    const id = caseId || `review-${Date.now()}`;
    if (!caseId) setCaseId(id);
    const profile = latestAnalysis.intakeProfile || profileDraft || null;
    const activeMessage = [...messages].reverse().find((message) => message.analysis);
    const name = savedReviewName || patientCaseLabel(latestAnalysis, profile);
    const entry = await onSaveReview({
      id,
      analysis: latestAnalysis,
      intakeProfile: profile,
      name,
      helpIntent,
      findingsVariant: activeMessage?.findingsVariant || "full",
    });
    if (!entry) {
      throw new Error("Could not save the review before sending it.");
    }
    setSavedReviewName(entry.name || name);
    setReviewSaved(true);
    setSaveNaming(false);
    setSaveNotice(`Saved “${entry.name || name}”.`);
    const result = await submitPatientReviewToClinician(
      entry.id,
      clinicianId,
      consent,
      patientSession?.sessionToken,
    );
    if (result?.submission) {
      setSubmissionUpdates((current) => [
        result.submission,
        ...current.filter((item) => item.id !== result.submission.id),
      ]);
    }
    return result;
  }

  async function submitSavedReviewToClinician(entry, { clinicianId, consent }) {
    if (!patientSession || !entry?.id || entry.sessionType === "qa" || !entry.report) {
      throw new Error("Only saved medication reviews can be sent to a provider.");
    }
    const result = await submitPatientReviewToClinician(
      entry.id,
      clinicianId,
      consent,
      patientSession?.sessionToken,
    );
    if (result?.submission) {
      setSubmissionUpdates((current) => [
        result.submission,
        ...current.filter((item) => item.id !== result.submission.id),
      ]);
    }
    return result;
  }

  function pushAnalysis(analysis, lead, { findingsVariant = "full" } = {}) {
    markReviewDirty();
    setCaseId((prev) => prev || `review-${Date.now()}`);
    setLatestAnalysis(analysis);
    setMessages((prev) => {
      const analysisMessage = {
        id: `${Date.now()}-analysis`,
        role: "system",
        text: lead,
        analysis,
        findingsVariant,
      };
      // Drop prior report bubbles so a re-run does not stack old findings.
      const withoutReports = prev.filter((message) => !message.analysis);
      return insertMessageAfterIntake(withoutReports, analysisMessage, {
        anchor: (message) => message.kind === "review_form" || message.kind === "intake_form",
      });
    });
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
    const newMed = profile?.newMedication;
    const ageLead = newMed
      ? `Next we’ll check how ${newMed} fits with your other medicines.\n\n${AGE_FOLLOW_UP}`
      : AGE_FOLLOW_UP;
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-age-ask`, role: "system", text: ageLead },
    ]);
  }

  function medicationsForNewMedProfile(others = medicationsFromDraft()) {
    const newMed = String(profileDraft.newMedication || "").trim();
    const list = [];
    if (newMed) list.push(newMed);
    for (const name of others) {
      if (!list.some((item) => item.toLowerCase() === name.toLowerCase())) {
        list.push(name);
      }
    }
    return list;
  }

  async function runCostLookup(profile) {
    const medications = profile?.medications || [];
    const names = medicationNamesFromCostProfile(profile);
    if (!names.length || running) return;
    setRunning(true);
    setReviewTick(0);
    setGatherStep("reviewing");
    setError(null);
    const started = Date.now();
    const tickTimer = setInterval(() => {
      const elapsed = Date.now() - started;
      // This is only a waiting animation, not server-reported progress. Keep
      // the final step open until the analysis request actually completes.
      const nextTick = Math.min(REVIEW_STEPS.length - 1, Math.floor(elapsed / 600) + 1);
      setReviewTick(nextTick);
    }, 600);
    try {
      const analysis = await analyzeManual(
        intakeFromExtracted({
          medications,
          age: null,
          sex: null,
          allergies: [],
          labs: {},
        })
      );
      const enriched = enrichAnalysisWithIntake(analysis, { ...profile, medications: names });
      setReviewTick(REVIEW_STEPS.length);
      // Keep form mounted after cost findings (edit / re-run / safety handoff).
      setGatherStep("form_intake");
      setProfileDraft((prev) => ({ ...prev, ...profile, medications: profile.medications || names }));
      setCaseDraft(names.join("\n"));
      pushAnalysis(
        enriched,
        "Here are cash price estimates and lower-cost alternatives to discuss with your doctor or pharmacist.",
        { findingsVariant: "cost" }
      );
    } catch (err) {
      setError(patientFacingError(err));
      setGatherStep("form_intake");
    } finally {
      clearInterval(tickTimer);
      setRunning(false);
    }
  }

  async function runConfirmed(profile, { returnStep = "confirm" } = {}) {
    const extracted = profileToExtracted(profile);
    if (!extracted.medications?.length || running) return;
    setRunning(true);
    setReviewTick(0);
    setGatherStep("reviewing");
    setError(null);
    const started = Date.now();
    const tickTimer = setInterval(() => {
      const elapsed = Date.now() - started;
      // This is only a waiting animation, not server-reported progress. Keep
      // the final step open until the analysis request actually completes.
      const nextTick = Math.min(REVIEW_STEPS.length - 1, Math.floor(elapsed / 600) + 1);
      setReviewTick(nextTick);
    }, 600);
    try {
      const analysis = await analyzeManual(intakeFromExtracted(extracted));
      const enriched = enrichAnalysisWithIntake(analysis, profile);
      setReviewTick(REVIEW_STEPS.length);
      // Keep form_intake so ReviewIntakeFlow stays mounted with the filled cards
      // after findings (editable for a re-run). Other return paths still use null.
      setGatherStep(returnStep === "form_intake" ? "form_intake" : null);
      const newMed = profile?.newMedication;
      const lead = newMed
        ? `I reviewed ${newMed} with the rest of your regimen and the details you shared. Here’s what stood out for you to discuss with your doctor or pharmacist.`
        : "I reviewed your medications with the details you shared. Here’s what stood out for you to discuss with your doctor or pharmacist.";
      pushAnalysis(enriched, lead, newMed ? { findingsVariant: "new_med" } : {});
    } catch (err) {
      setError(patientFacingError(err));
      setGatherStep(returnStep);
    } finally {
      clearInterval(tickTimer);
      setRunning(false);
    }
  }

  function continueAfterAllergyIntake(profile) {
    if (resumeAfterSectionEdit(profile)) return;
    beginMedFollowUpOrConfirm(profile);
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
      const normalized = ensureCommonAllergyOptions(result?.options, medications);
      if (normalized.length) setAllergyChipOptions(normalized);
    } catch {
      // Offline → keep fallback chips (common / list / other / NKDA).
    }
  }

  function answeredQuestionIdsFromProfile(profile) {
    const ids = new Set();
    for (const answers of Object.values(profile?.medFollowUps || {})) {
      Object.keys(answers || {}).forEach((id) => ids.add(id));
    }
    // Demographics OB answer (asked after Pregnant or Breastfeeding) must
    // suppress the patient-level high-risk follow-up block later.
    if (profile?.obCare != null && profile.obCare !== "") {
      ids.add("ob_care");
    }
    return [...ids];
  }

  function clearObCareFromProfile(profile) {
    const next = { ...profile };
    delete next.obCare;
    const prior = next.medFollowUps || {};
    const patientBag = prior[PATIENT_FOLLOWUP_KEY];
    if (patientBag && typeof patientBag === "object" && "ob_care" in patientBag) {
      const restPatient = { ...patientBag };
      delete restPatient.ob_care;
      next.medFollowUps = { ...prior };
      if (Object.keys(restPatient).length) {
        next.medFollowUps[PATIENT_FOLLOWUP_KEY] = restPatient;
      } else {
        delete next.medFollowUps[PATIENT_FOLLOWUP_KEY];
        if (!Object.keys(next.medFollowUps).length) {
          delete next.medFollowUps;
        }
      }
    }
    return next;
  }

  function withObCareAnswer(profile, answer) {
    const prior = profile.medFollowUps || {};
    return {
      ...profile,
      obCare: answer,
      medFollowUps: {
        ...prior,
        [PATIENT_FOLLOWUP_KEY]: {
          ...(prior[PATIENT_FOLLOWUP_KEY] || {}),
          ob_care: answer,
        },
      },
    };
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
            .filter((lab) => lab?.key !== "crcl")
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
      beginConfirmStep(profile);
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
        text: "Reviewing your answers for any high-risk medication concerns…",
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
      // Persist derived numeric labs except CrCl (always calculated). Documented
      // eGFR stays patient-entered; calculated eGFR is filled at analysis time.
      if (result?.labs && typeof result.labs === "object") {
        const derived = {};
        for (const [key, value] of Object.entries(result.labs)) {
          if (key === "crcl" || key === "egfr") continue;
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
      beginLabsStep(nextProfile);
      return;
    }
    setFollowUpQueue(queue);
    setFollowUpMedIndex(0);
    setFollowUpQuestionIndex(0);
    const first = queue[0];
    const question = first.questions[0];
    setFollowUpNeedsOtherText(false);
    setFollowUpNeedsExactDate(false);
    setSelectedFollowUpMulti([]);
    if (question.id === "allergy_reaction") {
      setAllergyReactionOptions(recommendAllergyReactionOptions(nextProfile.allergies || []));
    }
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-followup-intro`, role: "system", text: MED_FOLLOWUP_INTRO },
      {
        id: `${Date.now()}-followup-med`,
        role: "system",
        text: followUpQuestionMessage(first, question),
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
    beginAllergyStep(next);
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
      allergyDetails,
      {
        allergyDetailsByMed: profile.allergyDetailsByMed,
        medFollowUps: profile.medFollowUps,
      }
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
      labs: labsWithoutWeight(profile.labs || {}),
      weight_kg: profileWeightKg(profile),
      conditions,
      allergyDetails,
      medFollowUps: profile.medFollowUps || {},
      obCare: profile.obCare ?? null,
    };
  }

  function resolveFollowUpMedication(question, analysis, profile) {
    const summary = analysis?.summary;
    const q = String(question || "").toLowerCase();
    for (const med of summary?.medications || []) {
      const name = String(med.generic_name || med.raw_name || med.name || "").trim();
      if (!name) continue;
      const token = name.toLowerCase().split(/\s+/)[0];
      if (q.includes(name.toLowerCase()) || (token.length >= 4 && q.includes(token))) {
        return name;
      }
    }
    if (profile?.newMedication) {
      return String(profile.newMedication).trim();
    }
    const meds = summary?.medications || [];
    if (meds.length === 1) {
      const med = meds[0];
      return String(med.generic_name || med.raw_name || med.name || "").trim() || null;
    }
    if ((profile?.medications || []).length === 1) {
      return String(profile.medications[0]).trim();
    }
    return null;
  }

  function clarifiedMedicationQuestion(question, medication) {
    const q = String(question || "").trim();
    const med = String(medication || "").trim();
    if (!q || !med) return q;
    const qLower = q.toLowerCase();
    const medLower = med.toLowerCase();
    const medToken = medLower.split(/\s+/)[0];
    if (qLower.includes(medLower) || (medToken.length >= 4 && qLower.includes(medToken))) {
      return q;
    }
    if (/\b(with|without)\s+food\b/i.test(q) || /\bempty stomach\b/i.test(q)) {
      return `Should I take ${med} with food?`;
    }
    if (!/\?\s*$/.test(q)) {
      return `${q} about ${med}?`;
    }
    return q;
  }

  async function submitPostReviewFollowUp(question, { inlineQuestion = null } = {}) {
    const trimmed = String(question || "").trim();
    if (!trimmed || !latestAnalysis?.summary) return;
    const medication = resolveFollowUpMedication(trimmed, latestAnalysis, profileDraft);
    if (medication && !isReviewMetaFollowUpQuestion(trimmed)) {
      const questionText = clarifiedMedicationQuestion(trimmed, medication);
      const questionId = resolveMedicationQuestionId(questionText);
      await answerMedicationQuestion(
        medication,
        questionText,
        {},
        questionId,
        { inlineQuestion }
      );
      return;
    }
    await askAboutReview(trimmed, { inlineQuestion });
  }

  async function askAboutReview(question, { inlineQuestion = null } = {}) {
    if (!latestAnalysis?.summary) return;
    setAsking(true);
    const answerId = `${Date.now()}-answer`;
    setMessages((prev) => [
      ...prev,
      {
        id: answerId,
        role: "system",
        kind: "ask_answer",
        text: "",
        streaming: true,
        evidence: [],
        inlineQuestion,
      },
    ]);
    let evidence = askAnswerEvidenceLinks(question, latestAnalysis);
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
          onDone: (payload) => {
            evidence = askAnswerEvidenceLinks(
              question,
              latestAnalysis,
              payload?.evidence
            );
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
                  || "I can only talk about what’s in this review. Ask your doctor or pharmacist for anything else.",
                streaming: false,
                evidence,
              }
            : m
        )
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId
            ? {
                ...m,
                text: patientFacingError(err),
                streaming: false,
                evidence: askAnswerEvidenceLinks(question, latestAnalysis),
              }
            : m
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

    // Chip-only screens: ignore typed Enter/Send even if the textarea is somehow enabled.
    if (
      isPatientComposerLocked({
        busy: false,
        gatherStep,
        helpIntent,
        latestAnalysis,
        mqGate,
        followUpNeedsOtherText,
      })
    ) {
      return;
    }

    if (gatherStep === "form_intake") {
      if (latestAnalysis && !looksLikeCaseUpdate(trimmed)) {
        setMessages((prev) => [
          ...prev,
          { id: `${Date.now()}-user`, role: "user", text: trimmed },
        ]);
        setInput("");
        await submitPostReviewFollowUp(trimmed);
        return;
      }
      // Conversational input feeds the progressive form via /api/extract/case.
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: trimmed },
      ]);
      setInput("");
      reviewFlowRef.current?.ingestFreeText(trimmed);
      return;
    }

    if (gatherStep === "intent" || gatherStep === "mq_medication"
      || gatherStep === "nm_medication") {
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
      const nextProfile = (() => {
        let profile = { ...profileDraft, age };
        if (profile.sex === "female" && !pregnancyIntakeApplicable(profile)) {
          profile = applyReproductiveIntakeSkipProfile(profile);
        }
        return profile;
      })();
      setProfileDraft(nextProfile);
      if (resumeAfterSectionEdit(nextProfile)) return;
      setGatherStep("sex");
      return;
    }

    if (DEMOGRAPHIC_STEPS.has(gatherStep) || CHOICE_STEPS.has(gatherStep) || gatherStep === "lab_enter") {
      // Choice chips / structured forms handle these steps.
      return;
    }

    if (gatherStep === "med_followup" && followUpNeedsOtherText) {
      const medName = currentFollowUp?.medication;
      const nextProfile = syncAllergyDetailsFromAnswer(
        {
          ...profileDraft,
          medFollowUps: {
            ...(profileDraft.medFollowUps || {}),
            [medName]: {
              ...((profileDraft.medFollowUps || {})[medName] || {}),
              allergy_reaction_other: trimmed,
            },
          },
        },
        "allergy_reaction_other",
        trimmed,
        medName
      );
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: trimmed },
      ]);
      setInput("");
      setFollowUpNeedsOtherText(false);
      setProfileDraft(nextProfile);
      advanceFollowUpQueue(nextProfile);
      return;
    }

    // Chip-driven steps: ignore typed submit (composer should be locked).
    if (
      CHOICE_STEPS.has(gatherStep)
      || DEMOGRAPHIC_STEPS.has(gatherStep)
      || (gatherStep === "med_followup" && !followUpNeedsOtherText)
    ) {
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
      // Free-text case updates after analysis — restart the locked intake path.
      setCaseDraft(trimmed);
      beginAgeStep({ medications: medicationsFromDraft(trimmed) });
      return;
    }
    await submitPostReviewFollowUp(trimmed);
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
      setError(patientFacingError(err));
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

  function handleBack() {
    if (showHelpIntents) {
      onBack?.();
      return;
    }
    onNewReview?.();
  }

  const showMedUpload = (
    gatherStep === "intent"
    || gatherStep === "mq_medication"
    || gatherStep === "nm_medication"
  ) && !latestAnalysis;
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
    && !latestAnalysis
    && (
      Boolean(caseDraft.trim())
      || (helpIntent === "new_med" && Boolean(profileDraft.newMedication))
    );
  // Progressive intake forms: stay mounted (hidden) while the engine runs, and
  // remain after findings/answers so filled cards stay editable / printable.
  // Declared before showCostAfter / showComposer (const TDZ).
  const showIntentForm =
    FORM_INTENTS.has(helpIntent)
    && (
      gatherStep === "form_intake"
      || gatherStep === "reviewing"
      || gatherStep === "mq_answering"
      || gatherStep === "se_answering"
      || Boolean(latestAnalysis)
      || Boolean(askSessionDone)
    );
  // After-cost chips live in CostIntakeFlow when the form is mounted; this
  // fallback is only for a cost result without the form still on screen.
  const showCostAfter =
    Boolean(latestAnalysis)
    && helpIntent === "lower_cost"
    && !asking
    && !running
    && !showIntentForm;
  const showSexPrompts = gatherStep === "sex" && !latestAnalysis;
  const showReproductivePrompts = gatherStep === "reproductive" && !latestAnalysis;
  const showObCarePrompts = gatherStep === "ob_care" && !latestAnalysis;
  const allergyOptions = (allergyChipOptions.length
    ? allergyChipOptions
    : recommendAllergyOptions(profileDraft.medications || [])
  );
  const showAllergyPrompts = gatherStep === "allergies" && !latestAnalysis;
  const showAllergyListPick = gatherStep === "allergy_list_pick" && !latestAnalysis;
  const showLabPrompts = gatherStep === "labs" && labPanels.length > 0 && !latestAnalysis;
  const showLabEnter = gatherStep === "lab_enter" && !latestAnalysis;
  const currentFollowUp = followUpQueue[followUpMedIndex] || null;
  const currentFollowUpQuestion = currentFollowUp?.questions?.[followUpQuestionIndex] || null;
  const showMedFollowUp = gatherStep === "med_followup" && currentFollowUpQuestion && !latestAnalysis;
  const showConfirm = gatherStep === "confirm" && !latestAnalysis;
  const showReviewing = gatherStep === "reviewing" || running;
  // Form owns intake; composer is for post-result follow-ups (not cost lookup).
  const formIntakeActive = Boolean(showIntentForm && !latestAnalysis);
  const showComposer = !formIntakeActive;
  const followUpOptions = currentFollowUpQuestion?.id === "allergy_reaction"
    && allergyReactionOptions.length
    ? allergyReactionOptions
    : (currentFollowUpQuestion?.options || []);
  const composerInputLocked = isPatientComposerLocked({
    busy,
    gatherStep,
    helpIntent,
    latestAnalysis,
    mqGate,
    followUpNeedsOtherText,
  });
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
  const intakeProgress = intakeProgressRaw && gatherStep !== "form_intake"
    ? {
      ...intakeProgressRaw,
      percent: Math.max(progressFloor, intakeProgressRaw.percent),
      title: intakeProgressTitleForIntent(helpIntent),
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
      || gatherStep === "nm_medication"
      || mqOtherMedGate
      || gatherStep === "age"
      || gatherStep === "allergy_other"
    );
  const ageAutocomplete = gatherStep === "age";
  const allergyAutocomplete = gatherStep === "allergy_other";

  function setMedSuggestionList(suggestions) {
    rememberMedicationNames(medCatalogRef.current, suggestions);
    setMedSuggestions(suggestions);
  }

  function addPickedMedication(item) {
    const canonical = suggestionName(item);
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

    if (gatherStep === "nm_medication") {
      rememberMedicationNames(medCatalogRef.current, [canonical]);
      setInput("");
      setMedSuggestions([]);
      setActiveSuggestion(0);
      setProfileDraft((prev) => ({ ...prev, newMedication: canonical }));
      setCaseDraft("");
      setGatherStep("intent");
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: canonical },
        {
          id: `${Date.now()}-nm-others`,
          role: "system",
          text: NEW_MED_OTHERS_FOLLOW_UP,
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
    void answerMedicationQuestion(medication, questionText, nextFacts, questionId);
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

  async function answerMedicationQuestion(
    medication,
    questionText,
    facts,
    questionId = mqQuestionId,
    { inlineQuestion = null } = {}
  ) {
    setGatherStep("mq_answering");
    setAsking(true);
    setAskSessionDone(false);
    const answerId = `${Date.now()}-mq-answer`;
    setMessages((prev) => [
      ...prev,
      {
        id: answerId,
        role: "system",
        kind: "ask_answer",
        text: "",
        streaming: true,
        evidence: [],
        medication,
        inlineQuestion,
      },
    ]);
    let evidence = [];
    try {
      const full = await streamMedicationQuestion(
        { medication, question: questionText, facts, questionId },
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
                kind: "ask_answer",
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
      setMqMedication(medication);
      setMqQuestion(questionText);
      setMqQuestionId(questionId);
      setMqFacts(facts || {});
      setMqGate(null);
      setAskSessionDone(true);
      setGatherStep("form_intake");
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId ? { ...m, text: patientFacingError(err), streaming: false } : m
        )
      );
      setAskSessionDone(true);
      setGatherStep("form_intake");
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
    if (composerInputLocked) return;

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
      || gatherStep === "nm_medication"
      || (gatherStep === "mq_gate" && mqGate?.id === "other_medication")
    );
    if (!show) {
      if (autocompleteTimerRef.current) clearTimeout(autocompleteTimerRef.current);
      setInput(next);
      setMedSuggestions([]);
      return;
    }

    const token = currentMedToken(next);
    const suggestionLimit = medicationSuggestionLimit(token);
    // While the API request is in flight, only keep previously shown API hits
    // that still match — never invent names from a local drug catalog.
    const nextSuggestions = filterMedicationsPreservingOrder(token, medSuggestions, {
      limit: suggestionLimit,
    });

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
        const rows = medicationSuggestionsFromApiResponse(response, token, {
          limit: suggestionLimit,
        });
        if (rows.length) {
          rememberMedicationNames(medCatalogRef.current, rows);
          setMedSuggestionList(rows);
          setActiveSuggestion(0);
        } else {
          setMedSuggestionList([]);
        }
      } catch {
        // API unavailable — clear stale local suggestions rather than faking a catalog.
        if (requestId === autocompleteRequestRef.current) {
          setMedSuggestionList([]);
        }
      }
    }, AUTOCOMPLETE_DEBOUNCE_MS);
  }

  function chooseSuggestion(item) {
    if (ageAutocomplete) {
      setInput(String(suggestionDisplay(item) || suggestionName(item)));
      setMedSuggestions([]);
      setActiveSuggestion(0);
      return;
    }
    if (allergyAutocomplete) {
      const label = suggestionDisplay(item) || suggestionName(item);
      const match = allergySuggestions[activeSuggestion]
        || allergySuggestions.find((row) => allergyDisplayLabel(row) === label)
        || { name: label, reported_allergen: label, normalized_name: label };
      addAllergyFromRxNormSuggestion(match);
      return;
    }
    addPickedMedication(item);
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
    setSeMedication(null);
    setAskSessionDone(false);
    medCatalogRef.current = new Map();
    setError(null);
    if (FORM_INTENTS.has(intent.id)) {
      // Progressive form-card intake — handlers below still run the same pipelines.
      setGatherStep("form_intake");
    } else {
      setGatherStep("intent");
    }
    setMessages((prev) => {
      const next = [
        ...prev,
        { id: `${Date.now()}-user`, role: "user", text: intent.label },
        { id: `${Date.now()}-followup`, role: "system", text: intent.followUp },
      ];
      if (intent.id === "review_all") return appendReviewFormAnchor(next);
      if (FORM_INTENTS.has(intent.id)) return appendIntakeFormAnchor(next, intent.id);
      return next;
    });
  }

  async function answerSideEffectQuestion(medication, questionText) {
    setGatherStep("se_answering");
    setAsking(true);
    setAskSessionDone(false);
    const answerId = `${Date.now()}-se-answer`;
    setMessages((prev) => [
      ...prev,
      {
        id: answerId,
        role: "system",
        kind: "ask_answer",
        text: "",
        streaming: true,
        evidence: [],
        medication,
      },
    ]);
    let evidence = [];
    try {
      const full = await streamMedicationQuestion(
        {
          medication,
          question: questionText,
          facts: {},
          questionId: SIDE_EFFECT_QUESTION_ID,
        },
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
                kind: "ask_answer",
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
      setSeMedication(medication);
      setAskSessionDone(true);
      setGatherStep("form_intake");
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId ? { ...m, text: patientFacingError(err), streaming: false } : m
        )
      );
      setAskSessionDone(true);
      setGatherStep("form_intake");
    } finally {
      setAsking(false);
    }
  }

  function restartSideEffectFlow() {
    if (busy) return;
    setSeMedication(null);
    setAskSessionDone(false);
    setGatherStep("form_intake");
  }

  function handoffToReviewAllFromSideEffect() {
    if (busy) return;
    setHelpIntent("review_all");
    setSeMedication(null);
    setAskSessionDone(false);
    setCaseDraft("");
    setProfileDraft({});
    setLatestAnalysis(null);
    markReviewDirty();
    setGatherStep("form_intake");
    const reviewIntent = HELP_INTENTS.find((item) => item.id === "review_all");
    setMessages((prev) => appendReviewFormAnchor([
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: "Review all of my medications",
      },
      {
        id: `${Date.now()}-review-handoff`,
        role: "system",
        text: reviewIntent?.followUp
          || "Let’s review your medications together.",
      },
    ]));
  }

  function handoffToReviewAllFromCost() {
    if (busy || !latestAnalysis) return;
    const fromProfile = latestAnalysis?.summary?.intake_profile?.medications;
    const rawMeds = (Array.isArray(fromProfile) && fromProfile.length)
      ? fromProfile
      : medicationsFromDraft();
    const medications = medicationNamesFromCostProfile({ medications: rawMeds });
    setHelpIntent("review_all");
    setAskSessionDone(false);
    setLatestAnalysis(null);
    markReviewDirty();
    setCaseDraft(medications.join("\n"));
    setProfileDraft(medications.length ? { medications } : {});
    setGatherStep("form_intake");
    const reviewIntent = HELP_INTENTS.find((item) => item.id === "review_all");
    setMessages((prev) => appendReviewFormAnchor([
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: "Review all of my medications for safety too",
      },
      {
        id: `${Date.now()}-cost-review`,
        role: "system",
        text: medications.length
          ? (
            `We’ll review ${medications.join(", ")} for safety.\n\n`
            + "Your medicines are already in the form below — add or remove any, then continue."
          )
          : (reviewIntent?.followUp || "Let’s review your medications together."),
      },
    ]));
  }

  function chooseSexOption(option) {
    if (busy || gatherStep !== "sex") return;
    let nextProfile = { ...profileDraft, sex: option.sex };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option.label },
    ]);

    if (option.sex === "female") {
      if (!pregnancyIntakeApplicable(nextProfile)) {
        nextProfile = applyReproductiveIntakeSkipProfile(nextProfile);
        setProfileDraft(nextProfile);
        if (resumeAfterSectionEdit(nextProfile)) return;
        completeDemographicIntake(nextProfile);
        return;
      }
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
    nextProfile = clearObCareFromProfile(nextProfile);
    setProfileDraft(nextProfile);
    if (resumeAfterSectionEdit(nextProfile)) return;
    completeDemographicIntake(nextProfile);
  }

  function chooseReproductiveOption(option) {
    if (busy || gatherStep !== "reproductive") return;
    let nextProfile = {
      ...profileDraft,
      pregnant: option.pregnant,
      breastfeeding: option.breastfeeding,
      menopausal: option.menopausal,
    };
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: option.label },
    ]);

    if (option.pregnant || option.breastfeeding) {
      // Re-ask OB whenever Pregnant or Breastfeeding is selected
      // (including section edits).
      nextProfile = clearObCareFromProfile(nextProfile);
      setProfileDraft(nextProfile);
      setGatherStep("ob_care");
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-ob-care-ask`,
          role: "system",
          text: OB_CARE_FOLLOW_UP,
        },
      ]);
      return;
    }

    nextProfile = clearObCareFromProfile(nextProfile);
    setProfileDraft(nextProfile);
    if (resumeAfterSectionEdit(nextProfile)) return;
    completeDemographicIntake(nextProfile);
  }

  function chooseObCareOption(option) {
    if (busy || gatherStep !== "ob_care") return;
    const nextProfile = withObCareAnswer(profileDraft, option.label);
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
        allergyDetailsByMed: undefined,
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
    continueAfterAllergyIntake(nextProfile);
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
    continueAfterAllergyIntake(nextProfile);
  }

  function syncAllergyDetailsFromAnswer(profile, questionId, value, medication = null) {
    if (!ALLERGY_DETAIL_FOLLOWUP_IDS.has(questionId)) return profile;
    const medName = String(medication || "").trim();
    const priorByMed = profile.allergyDetailsByMed || {};
    const base = medName
      ? { ...(priorByMed[medName] || {}) }
      : { ...(profile.allergyDetails || {}) };
    if (questionId === "allergy_reaction") {
      base.reactions = Array.isArray(value)
        ? value
        : String(value || "").split(",").map((s) => s.trim()).filter(Boolean);
    } else if (questionId === "allergy_reaction_other") {
      base.otherDescription = value;
    } else if (questionId === "allergy_timing") {
      base.timing = value;
    } else if (questionId === "allergy_emergency") {
      base.emergency = Array.isArray(value)
        ? value
        : String(value || "").split(",").map((s) => s.trim()).filter(Boolean);
    } else if (questionId === "allergy_when") {
      base.when = value;
    } else if (questionId === "allergy_rechallenge") {
      base.rechallenge = value;
    }
    if (!medName) {
      return { ...profile, allergyDetails: base };
    }
    return {
      ...profile,
      // Keep last-written blob for older review helpers; confirm uses by-med / follow-ups.
      allergyDetails: base,
      allergyDetailsByMed: { ...priorByMed, [medName]: base },
    };
  }

  function chooseLabAction(action) {
    if (busy || gatherStep !== "labs") return;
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
    // Keep creatinine/eGFR already saved when skipping a follow-up (e.g. weight).
    const hasLabs = Object.keys(labsWithoutWeight(profileDraft.labs || {})).length > 0;
    const nextProfile = hasLabs
      ? { ...profileDraft }
      : { ...profileDraft, labs: {} };
    if (resumeAfterSectionEdit(nextProfile)) return;
    beginConfirmStep(nextProfile);
  }

  async function saveLabResults() {
    if (busy || gatherStep !== "lab_enter") return;
    const nextProfile = applyLabDraftToProfile(profileDraft, labDraft);
    const displayLabs = {
      ...labsWithoutWeight(nextProfile.labs || {}),
      ...(profileWeightKg(nextProfile) != null
        ? { weight_kg: profileWeightKg(nextProfile) }
        : {}),
    };
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: Object.keys(displayLabs).length
          ? Object.entries(displayLabs).map(([k, v]) => `${k}: ${v}`).join(", ")
          : "No lab values entered",
      },
    ]);
    setProfileDraft(nextProfile);
    setLabDraft({});

    // After creatinine, ask for still-missing CrCl inputs (weight) when needed.
    if (
      nextProfile.labs?.creatinine != null
      && profileWeightKg(nextProfile) == null
    ) {
      const panels = await resolveLabPanels(nextProfile);
      if (labPanelsNeedWeight(panels, nextProfile)) {
        setLabPanels(panels);
        setGatherStep("lab_enter");
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-weight-ask`,
            role: "system",
            text:
              "Thanks. To estimate creatinine clearance (CrCl), what’s your weight in kilograms?\n\n"
              + "You can enter it below, or continue without it.",
          },
        ]);
        return;
      }
    }

    if (resumeAfterSectionEdit(nextProfile)) return;
    beginConfirmStep(nextProfile);
  }

  function advanceFollowUpQueue(nextProfile) {
    setFollowUpNeedsOtherText(false);
    setFollowUpNeedsExactDate(false);
    setSelectedFollowUpMulti([]);
    setSelectedReactions([]);

    const medName = currentFollowUp?.medication || PATIENT_FOLLOWUP_KEY;
    const medAnswers = (nextProfile?.medFollowUps || {})[medName] || {};

    const nextQ = nextAskableFollowUpIndex(
      currentFollowUp?.questions,
      followUpQuestionIndex + 1,
      medAnswers
    );
    if (nextQ >= 0) {
      setFollowUpQuestionIndex(nextQ);
      const previousQuestion = currentFollowUp.questions[followUpQuestionIndex];
      const question = currentFollowUp.questions[nextQ];
      if (question.id === "allergy_reaction") {
        setAllergyReactionOptions(recommendAllergyReactionOptions(nextProfile.allergies || []));
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-followup-q`,
          role: "system",
          text: followUpQuestionMessage(currentFollowUp, question, { previousQuestion }),
        },
      ]);
      return;
    }

    for (let nextMed = followUpMedIndex + 1; nextMed < followUpQueue.length; nextMed += 1) {
      const item = followUpQueue[nextMed];
      const itemMed = item.medication || PATIENT_FOLLOWUP_KEY;
      const itemAnswers = (nextProfile?.medFollowUps || {})[itemMed] || {};
      const qIdx = nextAskableFollowUpIndex(item.questions, 0, itemAnswers);
      if (qIdx < 0) continue;
      setFollowUpMedIndex(nextMed);
      setFollowUpQuestionIndex(qIdx);
      const question = item.questions[qIdx];
      if (question.id === "allergy_reaction") {
        setAllergyReactionOptions(recommendAllergyReactionOptions(nextProfile.allergies || []));
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-followup-med`,
          role: "system",
          text: followUpQuestionMessage(item, question),
        },
      ]);
      return;
    }

    beginLabsStep(nextProfile);
  }

  function answerFollowUp(value, { display } = {}) {
    if (busy || gatherStep !== "med_followup" || !currentFollowUp || !currentFollowUpQuestion) return;
    const medName = currentFollowUp.medication || PATIENT_FOLLOWUP_KEY;
    const questionId = currentFollowUpQuestion.id;
    const prior = profileDraft.medFollowUps || {};
    const medAnswers = {
      ...(prior[medName] || {}),
      ...enrichFollowUpAnswer(questionId, value),
    };
    const nextFollowUps = { ...prior, [medName]: medAnswers };
    let nextProfile = { ...profileDraft, medFollowUps: nextFollowUps };
    nextProfile = syncAllergyDetailsFromAnswer(nextProfile, questionId, value, medName);

    const displayText = display
      ?? (Array.isArray(value) ? value.join(", ") : String(value));
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: displayText },
    ]);
    setProfileDraft(nextProfile);
    setInput("");
    setFollowUpNeedsExactDate(false);
    advanceFollowUpQueue(nextProfile);
  }

  function chooseFollowUpOption(option) {
    if (
      (currentFollowUpQuestion?.id === "start_date"
        || currentFollowUpQuestion?.id === "last_dose")
      && option === PICK_EXACT_DATE
    ) {
      setFollowUpNeedsExactDate(true);
      setInput("");
      return;
    }
    answerFollowUp(option);
  }

  function toggleFollowUpMultiOption(option) {
    if (busy || gatherStep !== "med_followup" || !currentFollowUpQuestion?.multi) return;
    const isEmergency = currentFollowUpQuestion.id === "allergy_emergency";
    if (isEmergency && option === "No emergency treatment") {
      setSelectedFollowUpMulti(["No emergency treatment"]);
      return;
    }
    setSelectedFollowUpMulti((prev) => {
      const withoutNone = isEmergency
        ? prev.filter((item) => item !== "No emergency treatment")
        : prev;
      return withoutNone.includes(option)
        ? withoutNone.filter((item) => item !== option)
        : [...withoutNone, option];
    });
  }

  function continueFollowUpMultiSelection() {
    if (
      busy
      || gatherStep !== "med_followup"
      || !currentFollowUpQuestion?.multi
      || !selectedFollowUpMulti.length
    ) {
      return;
    }
    if (
      currentFollowUpQuestion.id === "allergy_reaction"
      && selectedFollowUpMulti.includes("Other")
    ) {
      setSelectedReactions(selectedFollowUpMulti);
      const medName = currentFollowUp.medication || PATIENT_FOLLOWUP_KEY;
      const prior = profileDraft.medFollowUps || {};
      const medAnswers = {
        ...(prior[medName] || {}),
        allergy_reaction: selectedFollowUpMulti,
      };
      let nextProfile = {
        ...profileDraft,
        medFollowUps: { ...prior, [medName]: medAnswers },
      };
      nextProfile = syncAllergyDetailsFromAnswer(
        nextProfile,
        "allergy_reaction",
        selectedFollowUpMulti,
        medName
      );
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-user`,
          role: "user",
          text: selectedFollowUpMulti.join(", "),
        },
        {
          id: `${Date.now()}-reaction-other`,
          role: "system",
          text: "Please describe your reaction.",
        },
      ]);
      setProfileDraft(nextProfile);
      setFollowUpNeedsOtherText(true);
      setInput("");
      return;
    }
    answerFollowUp(selectedFollowUpMulti);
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
    if (busy || gatherStep !== "intent") return;
    const others = medicationsFromDraft();
    const canFinishNewMed = helpIntent === "new_med" && Boolean(profileDraft.newMedication);
    if (!others.length && !canFinishNewMed) return;
    setError(null);
    setMedSuggestions([]);
    setMessages((prev) => [
      ...prev,
      {
        id: `${Date.now()}-user`,
        role: "user",
        text: "Finished entering my medications",
      },
    ]);

    if (helpIntent === "new_med") {
      const medications = medicationsForNewMedProfile(others);
      const nextProfile = {
        ...profileDraft,
        medications,
        newMedication: profileDraft.newMedication || medications[0] || null,
      };
      if (editReturnToConfirmRef.current) {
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
      beginAgeStep(nextProfile);
      return;
    }

    if (editReturnToConfirmRef.current) {
      const nextProfile = { ...profileDraft, medications: others };
      setCaseDraft(others.join("\n"));
      setInput("");
      setActiveSuggestion(0);
      resumeAfterSectionEdit(nextProfile);
      return;
    }

    setCaseDraft(others.join("\n"));
    setInput("");
    setMedSuggestions([]);
    setActiveSuggestion(0);

    if (helpIntent === "lower_cost") {
      void runCostLookup({ medications: others });
      return;
    }

    beginAgeStep({ medications: others });
  }

  function handlePrintForProvider() {
    window.print();
  }

  // Print when there is a review/cost report or a completed ask / side-effect answer.
  const canPrintForProvider = Boolean(latestAnalysis) || Boolean(askSessionDone);
  const latestAnalysisMessageId = [...messages].reverse().find((message) => message.analysis)?.id;
  const isLatestAnalysisMessage = (message) => message.id === latestAnalysisMessageId;
  const latestAskAnswerMessageId = latestAskAnswerMessage(messages)?.id;
  const isLatestAskAnswerMessage = (message) => message.id === latestAskAnswerMessageId;
  const inlineAskAnswers = messages.reduce((answers, message) => {
    if (message.kind === "ask_answer" && message.inlineQuestion) {
      answers[message.inlineQuestion] = message;
    }
    return answers;
  }, {});

  return (
    <div className="patient-shell patient-shell--with-sidebar">
      <aside className="cmc-nav-rail patient-sidebar no-print" aria-label="Patient navigation">
        <div className="cmc-nav-brand">
          <p className="cmc-nav-kicker">OpenRx</p>
          <p className="cmc-nav-title">Patient portal</p>
        </div>

        {patientSession ? (
          <>
            <nav className="cmc-nav-list" aria-label="Primary">
              {[
                { id: "dashboard", label: "Dashboard" },
                { id: "inbox", label: "Inbox" },
                { id: "reports", label: "Reports" },
              ].map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`cmc-nav-item${patientView === item.id ? " cmc-nav-item--active" : ""}`}
                  aria-current={patientView === item.id ? "page" : undefined}
                  onClick={() => setPatientView(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </nav>
          </>
        ) : (
          <p className="muted patient-nav-guest-note">
            Save this review locally, then create an account to keep it across devices and send it to a provider.
          </p>
        )}
      </aside>

      {showGuestSavePrompt && !patientSession && (
        <SaveReviewPrompt
          onCreateAccount={() => {
            setShowGuestSavePrompt(false);
            continueGuestSave(onCreateAccountToSave);
          }}
          onDismiss={() => setShowGuestSavePrompt(false)}
        />
      )}

      <section className={`patient-main${patientView === "dashboard" ? "" : " patient-main--portal"}`}>
      {patientView === "inbox" && (
        <section className="patient-portal-panel" aria-labelledby="patient-inbox-title">
          <header className="patient-portal-header">
            <p className="cmc-nav-kicker">Patient portal</p>
            <h1 id="patient-inbox-title">Inbox</h1>
            <p>Track medication reviews you have shared with a clinician.</p>
          </header>
          {submissionUpdatesLoading && <p className="muted" role="status">Loading updates…</p>}
          {submissionUpdatesError && <p className="error-banner" role="alert">{submissionUpdatesError}</p>}
          {!submissionUpdatesLoading && !submissionUpdatesError && submissionUpdates.length === 0 && (
            <div className="patient-portal-empty">
              <h2>No messages yet</h2>
              <p>When you send a review, its status will appear here.</p>
            </div>
          )}
          <div className="patient-submission-list">
            {submissionUpdates.map((submission) => (
              <article key={submission.id} className="patient-submission-row">
                <div className="patient-submission-summary">
                  <div>
                    <h2>{submission.clinicianName}</h2>
                    <p>
                      Medication review · {submission.medicationCount ?? "—"} medicines · {formatSavedReviewWhen(submission.submittedAt)}
                    </p>
                    {submission.status === "declined" && (
                      <p className="muted">Choose another clinician from Reports to resend this review.</p>
                    )}
                  </div>
                  <span className={`patient-submission-status patient-submission-status--${submission.status}`}>
                    {patientSubmissionStatus(submission.status)}
                  </span>
                </div>
                {(submission.status === "accepted" || submission.status === "completed") && (
                  <div className="patient-submission-actions">
                    {submission.status === "completed" && submission.hasCompletionPdf && (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => {
                          void downloadPatientCompletionPdf(submission.id).catch((err) => {
                            setSubmissionUpdatesError(err?.message || "Could not download the clinician note PDF.");
                          });
                        }}
                      >
                        Download note PDF
                      </button>
                    )}
                    <button
                      type="button"
                      className="secondary-button"
                      aria-expanded={activeSubmissionId === submission.id}
                      onClick={() => setActiveSubmissionId((current) => (
                        current === submission.id ? null : submission.id
                      ))}
                    >
                      {activeSubmissionId === submission.id ? "Close messages" : "Message clinician"}
                    </button>
                  </div>
                )}
                {activeSubmissionId === submission.id
                  && (submission.status === "accepted" || submission.status === "completed") && (
                  <SubmissionConversation
                    submission={submission}
                    viewerRole="patient"
                    onLoad={loadPatientMessages}
                    onSend={sendPatientMessage}
                  />
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      {patientView === "reports" && (
        <section className="patient-portal-panel" aria-labelledby="patient-reports-title">
          <header className="patient-portal-header">
            <p className="cmc-nav-kicker">Patient portal</p>
            <h1 id="patient-reports-title">Clinical reports</h1>
            <p>Review the medication reports and answers saved to your account.</p>
          </header>
          {savedReviews.length === 0 ? (
            <div className="patient-portal-empty">
              <h2>No saved reports yet</h2>
              <p>Complete a medication review and save it to see it here.</p>
            </div>
          ) : (
            <div className="patient-report-list">
              {savedReviews.map((entry) => {
                const openable = isPatientCaseOpenable(entry);
                const expanded = expandedReportId === entry.id;
                return (
                  <article
                    key={entry.id}
                    className={`patient-report-row${expanded ? " patient-report-row--expanded" : ""}`}
                  >
                    <button
                      type="button"
                      className="patient-report-open"
                      onClick={() => {
                        if (!openable) return;
                        setExpandedReportId((current) => (current === entry.id ? null : entry.id));
                      }}
                      disabled={!openable}
                      aria-expanded={expanded}
                    >
                      <strong>{entry.name}</strong>
                      <span>
                        {entry.sessionType === "qa"
                          ? (entry.qaMeta?.medication || "Medication Q&A")
                          : `${entry.medCount ?? "—"} medicines · ${entry.risk || "Risk not determined"}`}
                        {entry.savedAt ? ` · ${formatSavedReviewWhen(entry.savedAt)}` : ""}
                      </span>
                    </button>
                    {entry.sessionType !== "qa" && entry.report && (
                      <PatientClinicianShare
                        compact
                        triggerLabel="Send to provider"
                        triggerClassName="secondary-button"
                        patientToken={patientSession?.sessionToken}
                        onSignIn={onRequireSignIn}
                        onSubmit={(options) => submitSavedReviewToClinician(entry, options)}
                        existingSubmission={latestSubmissionForReview(entry.id)}
                        onViewInbox={() => setPatientView("inbox")}
                      />
                    )}
                    <button
                      type="button"
                      className="link-button"
                      onClick={(event) => handleDeleteSavedReview(entry, event)}
                      aria-label={`Delete ${entry.name}`}
                    >
                      Delete
                    </button>
                    {expanded && (
                      <div className="patient-report-expanded">
                        {entry.sessionType === "qa" ? (
                          <div className="patient-report-expanded-body">
                            {(entry.messages || [])
                              .filter((message) => message.kind === "ask_answer" && message.text)
                              .slice(-1)
                              .map((message) => (
                                <p key={message.id || "answer"}>{message.text}</p>
                              ))}
                            {(entry.messages || []).every(
                              (message) => !(message.kind === "ask_answer" && message.text)
                            ) && (
                              <p className="muted">Saved answer details are not available for this report.</p>
                            )}
                          </div>
                        ) : entry.report ? (
                          <PatientFindingCards
                            analysis={entry.report}
                            variant={entry.findingsVariant || "full"}
                          />
                        ) : (
                          <p className="muted">Report details are not available for this saved entry.</p>
                        )}
                        {typeof onOpenSavedReview === "function" && openable && (
                          <button
                            type="button"
                            className="secondary-button"
                            onClick={() => onOpenSavedReview(entry)}
                          >
                            Open in Dashboard
                          </button>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
      <header className="patient-print-header print-only" aria-hidden="true">
        <p className="patient-print-brand">OpenRx</p>
        <h1 className="patient-print-title">{printTitleForIntent(helpIntent)}</h1>
        <p className="patient-print-date">{formatPrintDate()}</p>
        <p className="patient-print-note">
          Bring this printout to your doctor or pharmacist. These notes are for discussion —
          not instructions to change medicines on your own.
        </p>
      </header>

      {showBack && (
        <button className="link-button no-print" type="button" onClick={handleBack}>← Back</button>
      )}
      {intakeProgress?.visible && (
        <IntakeProgress
          title={intakeProgress.title}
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

      {canPrintForProvider && !latestAnalysis && (
        <div className="patient-print-bar no-print">
          <button
            type="button"
            className="secondary-button patient-print-button"
            onClick={handlePrintForProvider}
          >
            Print for your provider
          </button>
        </div>
      )}

      <div className="conversation-thread">
        <h2 className="patient-print-section-title print-only">Conversation</h2>
        {messages.map((message) => {
          if (message.kind === "review_form") {
            if (!showIntentForm || helpIntent !== "review_all") return null;
            return (
              // Stable list key — never remount/wipe filled answers when the
              // review_form message id is recreated or the thread is reordered.
              <div key="review-intake-anchor" className="intake-form-print-anchor">
                <h2 className="patient-print-section-title print-only">Your answers</h2>
                <ReviewIntakeFlow
                  ref={reviewFlowRef}
                  initialMedications={profileDraft.medications || []}
                  hidden={gatherStep === "reviewing"}
                  disabled={busy}
                  reviewed={Boolean(latestAnalysis)}
                  onSubmit={(profile) => {
                    setLatestAnalysis(null);
                    markReviewDirty();
                    setProfileDraft(profile);
                    setCaseDraft((profile.medications || []).join("\n"));
                    void runConfirmed(profile, { returnStep: "form_intake" });
                  }}
                />
              </div>
            );
          }
          if (message.kind === "intake_form") {
            if (!showIntentForm || message.formIntent !== helpIntent) return null;
            const formKey = `intake-form-${message.formIntent}`;
            const insertNotice = (text) => {
              setMessages((prev) => insertMessageAfterIntake(prev, createFormNotice(text), {
                anchor: (item) => item.kind === "intake_form" && item.formIntent === message.formIntent,
              }));
            };
            return (
              <div key={formKey} className="intake-form-print-anchor">
                <h2 className="patient-print-section-title print-only">Your answers</h2>
                {message.formIntent === "questions" && (
                  <MedicationQuestionFlow
                    disabled={busy}
                    hidden={gatherStep === "mq_answering"}
                    answered={askSessionDone}
                    onNotice={insertNotice}
                    onAsk={({ medication, question, questionId, facts }) => {
                      setMqMedication(medication);
                      setMqQuestion(question);
                      setMqQuestionId(questionId);
                      setMqFacts(facts || {});
                      setMessages((prev) => [
                        ...prev,
                        {
                          id: `${Date.now()}-user`,
                          role: "user",
                          text: question,
                        },
                      ]);
                      void answerMedicationQuestion(
                        medication,
                        question,
                        facts || {},
                        questionId
                      );
                    }}
                  />
                )}
                {message.formIntent === "side_effect" && (
                  <SideEffectIntakeFlow
                    disabled={busy}
                    hidden={gatherStep === "se_answering"}
                    answered={askSessionDone}
                    onNotice={insertNotice}
                    onAsk={({ medication, question }) => {
                      setSeMedication(medication);
                      setMessages((prev) => [
                        ...prev,
                        {
                          id: `${Date.now()}-user`,
                          role: "user",
                          text: question,
                        },
                      ]);
                      void answerSideEffectQuestion(medication, question);
                    }}
                    onAfterOption={(option) => {
                      setMessages((prev) => [
                        ...prev,
                        { id: `${Date.now()}-user`, role: "user", text: option.label },
                      ]);
                      if (option.id === "another") {
                        restartSideEffectFlow();
                        return;
                      }
                      if (option.id === "review_all") {
                        handoffToReviewAllFromSideEffect();
                      }
                    }}
                  />
                )}
                {message.formIntent === "new_med" && (
                  <ReviewIntakeFlow
                    ref={reviewFlowRef}
                    mode="new_med"
                    initialMedications={(profileDraft.medications || []).filter(
                      (name) => !profileDraft.newMedication
                        || name.toLowerCase() !== String(profileDraft.newMedication).toLowerCase()
                    )}
                    initialNewMedication={profileDraft.newMedication || null}
                    hidden={gatherStep === "reviewing"}
                    disabled={busy}
                    reviewed={Boolean(latestAnalysis)}
                    onSubmit={(profile) => {
                      setLatestAnalysis(null);
                      markReviewDirty();
                      setProfileDraft(profile);
                      setCaseDraft((profile.medications || []).join("\n"));
                      void runConfirmed(profile, { returnStep: "form_intake" });
                    }}
                  />
                )}
                {message.formIntent === "lower_cost" && (
                  <CostIntakeFlow
                    initialMedications={profileDraft.medications || medicationsFromDraft()}
                    initialProfile={profileDraft}
                    disabled={busy}
                    hidden={gatherStep === "reviewing"}
                    answered={Boolean(latestAnalysis)}
                    onNotice={insertNotice}
                    onSubmit={(profile) => {
                      setLatestAnalysis(null);
                      markReviewDirty();
                      setProfileDraft((prev) => ({ ...prev, ...profile }));
                      setCaseDraft(medicationNamesFromCostProfile(profile).join("\n"));
                      void runCostLookup(profile);
                    }}
                    onAfterOption={(option) => {
                      setMessages((prev) => [
                        ...prev,
                        { id: `${Date.now()}-user`, role: "user", text: option.label },
                      ]);
                      if (option.id === "review_all") {
                        handoffToReviewAllFromCost();
                      }
                    }}
                  />
                )}
              </div>
            );
          }
          if (message.inlineQuestion) return null;
          const isAskAnswer = message.kind === "ask_answer";
          const medicationNames = [
            message.medication,
            mqMedication,
            seMedication,
            ...(message.medications || []),
          ].filter(Boolean);
          const answerSegments = isAskAnswer && message.text
            ? segmentMedicationMentions(message.text, medicationNames)
            : null;
          const messageBody = (
            <>
              {message.text && (
                answerSegments ? (
                  <p className="thread-message-text">
                    {answerSegments.map((segment, index) => (
                      segment.type === "medication" ? (
                        <span key={`${message.id}-med-${index}`} className="med-answer-tag">
                          {segment.value}
                        </span>
                      ) : (
                        <span key={`${message.id}-text-${index}`}>{segment.value}</span>
                      )
                    ))}
                    {message.streaming ? "…" : ""}
                  </p>
                ) : (
                  <p className="thread-message-text">{message.text}{message.streaming ? "…" : ""}</p>
                )
              )}
              {Array.isArray(message.evidence) && message.evidence.length > 0 && (
                <div className="finding-evidence mq-evidence" aria-label="Evidence sources">
                  <span className="finding-evidence-label">Source</span>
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
            </>
          );
          return (
          <div
            key={message.id}
            className={
              `thread-message thread-message--${message.role}`
              + (isAskAnswer ? " thread-message--ask-answer" : "")
              + (messageSkipsPrint(message) ? " thread-message--print-skip" : "")
            }
          >
            {isAskAnswer ? (
              <div className="patient-print-report patient-print-answer">
                <h2 className="patient-print-section-title print-only">
                  {printAnswerSectionTitle(helpIntent)}
                </h2>
                {messageBody}
                {(onSaveReview || onCreateAccountToSave) && isLatestAskAnswerMessage(message) && (
                  <PatientReviewSaveActions
                    onRequestSaveReview={openSaveNaming}
                    saveNaming={saveNaming && isLatestAskAnswerMessage(message)}
                    saveNameDraft={saveNameDraft}
                    onSaveNameDraftChange={setSaveNameDraft}
                    onConfirmSaveReview={confirmSaveReview}
                    onCancelSaveReview={cancelSaveNaming}
                    accountPrompt={accountSavePrompt && isLatestAskAnswerMessage(message)}
                    onCreateAccount={() => continueGuestSave(onCreateAccountToSave)}
                    onSignIn={() => continueGuestSave(onSignInToSave)}
                    onCancelAccountPrompt={() => setAccountSavePrompt(false)}
                    savedReviewName={savedReviewName}
                    reviewSaved={reviewSaved}
                    onPrint={handlePrintForProvider}
                  />
                )}
              </div>
            ) : (
              messageBody
            )}
            {message.analysis && (
              <div className="patient-print-report">
                <h2 className="patient-print-section-title print-only">
                  {printReportSectionTitle(message.findingsVariant)}
                </h2>
                <PatientFindingCards
                  analysis={message.analysis}
                  variant={message.findingsVariant || "full"}
                  asking={asking}
                  onPrint={handlePrintForProvider}
                  onAnalysisUpdate={(nextAnalysis) => {
                    if (!nextAnalysis) return;
                    setLatestAnalysis(nextAnalysis);
                    setMessages((prev) => prev.map((entry) => (
                      entry.id === message.id
                        ? { ...entry, analysis: nextAnalysis }
                        : entry
                    )));
                    setReviewSaved(false);
                  }}
                  onRequestSaveReview={
                    isLatestAnalysisMessage(message) ? openSaveNaming : undefined
                  }
                  saveNaming={saveNaming && isLatestAnalysisMessage(message)}
                  saveNameDraft={saveNameDraft}
                  onSaveNameDraftChange={setSaveNameDraft}
                  onConfirmSaveReview={confirmSaveReview}
                  onCancelSaveReview={cancelSaveNaming}
                  accountPrompt={accountSavePrompt && isLatestAnalysisMessage(message)}
                  onCreateAccount={() => continueGuestSave(onCreateAccountToSave)}
                  onSignIn={() => continueGuestSave(onSignInToSave)}
                  onCancelAccountPrompt={() => setAccountSavePrompt(false)}
                  savedReviewName={savedReviewName}
                  reviewSaved={reviewSaved}
                  inlineAskAnswers={inlineAskAnswers}
                  onSubmitToClinician={
                    patientSession && isLatestAnalysisMessage(message)
                      ? submitLatestReviewToClinician
                      : undefined
                  }
                  patientToken={patientSession?.sessionToken}
                  onRequireSignIn={onRequireSignIn}
                  existingSubmission={latestSubmissionForReview(caseId)}
                  onViewInbox={() => setPatientView("inbox")}
                  onAskQuestion={async (question, { onDelta } = {}) => {
                    if (asking || busy) {
                      throw new Error("Still answering the previous question.");
                    }
                    const trimmed = String(question || "").trim();
                    if (!trimmed || !latestAnalysis?.summary) {
                      throw new Error("Open a completed review before asking follow-up questions.");
                    }
                    setAsking(true);
                    try {
                      const medication = resolveFollowUpMedication(
                        trimmed,
                        latestAnalysis,
                        profileDraft,
                      );
                      if (medication && !isReviewMetaFollowUpQuestion(trimmed)) {
                        const questionText = clarifiedMedicationQuestion(trimmed, medication);
                        const questionId = resolveMedicationQuestionId(questionText);
                        let serverEvidence = [];
                        const full = await streamMedicationQuestion(
                          {
                            medication,
                            question: questionText,
                            facts: {},
                            questionId,
                          },
                          {
                            onDelta: (_delta, soFar) => onDelta?.(soFar),
                            onDone: (payload) => {
                              serverEvidence = payload?.evidence || payload?.context?.evidence || [];
                            },
                          },
                        );
                        return {
                          text:
                            full
                            || "I couldn’t find enough label information to answer that safely. "
                              + "A pharmacist or doctor can help with this question.",
                          evidence: askAnswerEvidenceLinks(
                            questionText,
                            latestAnalysis,
                            serverEvidence,
                          ),
                        };
                      }

                      let evidence = askAnswerEvidenceLinks(trimmed, latestAnalysis);
                      const full = await streamAssistant(
                        {
                          question: trimmed,
                          context: latestAnalysis.summary,
                          audience: "patient",
                        },
                        {
                          onDelta: (_delta, soFar) => onDelta?.(soFar),
                          onDone: (payload) => {
                            evidence = askAnswerEvidenceLinks(
                              trimmed,
                              latestAnalysis,
                              payload?.evidence,
                            );
                          },
                        },
                      );
                      return {
                        text:
                          full
                          || "I can only talk about what’s in this review. Ask your doctor or pharmacist for anything else.",
                        evidence,
                      };
                    } finally {
                      setAsking(false);
                    }
                  }}
                />
              </div>
            )}
          </div>
          );
        })}

        {showHelpIntents && (
          <div className="intent-prompts intent-prompts--entry" role="group" aria-label="How can I help">
            {HELP_INTENTS.map((intent) => (
              <button
                key={intent.id}
                type="button"
                className="intent-prompt intent-prompt--entry"
                disabled={busy}
                onClick={() => chooseHelpIntent(intent)}
              >
                <span className="intent-prompt-icon" aria-hidden="true">{intent.icon}</span>
                <span className="intent-prompt-copy">
                  <span className="intent-prompt-title">{intent.label}</span>
                  <span className="intent-prompt-desc">{intent.description}</span>
                </span>
                <span className="intent-prompt-arrow" aria-hidden="true">→</span>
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

        {showCostAfter && (
          <div className="intent-prompts" role="group" aria-label="After cost lookup">
            {COST_AFTER_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={handoffToReviewAllFromCost}
              >
                {option.label}
              </button>
            ))}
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

        {showObCarePrompts && (
          <div className="intent-prompts" role="group" aria-label="OB/GYN care">
            {OB_CARE_OPTIONS.map((option) => (
              <button
                key={option.id}
                type="button"
                className="intent-prompt"
                disabled={busy}
                onClick={() => chooseObCareOption(option)}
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

        {showMedFollowUp && followUpOptions.length > 0 && !followUpNeedsOtherText && !followUpNeedsExactDate && (
          <>
            <div className="intent-prompts" role="group" aria-label="Medication follow-up">
              {followUpOptions.map((option) => (
                <button
                  key={option}
                  type="button"
                  className={
                    currentFollowUpQuestion?.multi
                      && selectedFollowUpMulti.includes(option)
                      ? "intent-prompt intent-prompt--selected"
                      : "intent-prompt"
                  }
                  disabled={busy}
                  onClick={() => (
                    currentFollowUpQuestion?.multi
                      ? toggleFollowUpMultiOption(option)
                      : chooseFollowUpOption(option)
                  )}
                >
                  {option}
                </button>
              ))}
            </div>
            {currentFollowUpQuestion?.multi && selectedFollowUpMulti.length > 0 && (
              <div className="intent-prompts">
                <button
                  type="button"
                  className="intent-prompt"
                  disabled={busy}
                  onClick={continueFollowUpMultiSelection}
                >
                  Continue
                </button>
              </div>
            )}
          </>
        )}

        {showMedFollowUp
          && !followUpNeedsOtherText
          && (followUpNeedsExactDate || currentFollowUpQuestion?.type === "date")
          && (
          <div
            className="lab-enter-form"
            role="group"
            aria-label={
              currentFollowUpQuestion?.id === "last_dose"
                ? "Last dose date"
                : "Start date"
            }
          >
            <label className="lab-enter-field">
              <span>
                {currentFollowUpQuestion?.id === "last_dose"
                  ? "Pick a last dose date"
                  : "Pick a start date"}
              </span>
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
                answerFollowUp(iso, { display: label });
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
        {saveNotice && <p className="provider-save-notice muted" role="status">{saveNotice}</p>}
        <div ref={bottomRef} />
      </div>

      {showComposer && (
      <div className="composer-wrap no-print">
        {autocompleteEnabled
          && medSuggestions.length > 0
          && (gatherStep !== "age" || composerFocused) && (
          <div
            ref={suggestionsListRef}
            className="composer-suggestions"
            role="listbox"
            aria-label={ageAutocomplete ? "Age suggestions" : "Medication suggestions"}
          >
            {medSuggestions.map((item, index) => {
              const label = suggestionDisplay(item) || suggestionName(item);
              const pickKey = suggestionName(item) || label;
              return (
              <button
                key={`${pickKey}::${label}`}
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
                  chooseSuggestion(item);
                }}
              >
                {label}
              </button>
              );
            })}
          </div>
        )}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            if (composerInputLocked) return;
            if (gatherStep === "intent" || gatherStep === "mq_medication"
              || gatherStep === "nm_medication"
              || mqOtherMedGate) {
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
              if (composerInputLocked) {
                if (e.key === "Enter") e.preventDefault();
                return;
              }
              if ((gatherStep === "intent" || gatherStep === "mq_medication"
                || gatherStep === "nm_medication"
                || mqOtherMedGate || gatherStep === "allergy_other") && medSuggestions.length > 0) {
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
                if (gatherStep === "intent" || gatherStep === "mq_medication"
                  || gatherStep === "nm_medication"
                  || mqOtherMedGate || gatherStep === "allergy_other") return;
                setMedSuggestions([]);
                submitText(input);
              }
            }}
            placeholder={
              latestAnalysis
                ? "Ask a follow-up, or update your medicines…"
                : gatherStep === "allergy_other"
                  ? "Type to search, then pick a suggestion…"
                  : followUpNeedsOtherText
                    ? "Describe your reaction…"
                  : gatherStep === "mq_question"
                    ? "Or type your own question…"
                  : mqOtherMedGate
                    ? "Type to search, then pick a medication…"
                  : gatherStep === "mq_gate" && mqGate?.freeText
                    ? (mqGate.placeholder || "Type your answer…")
                  : gatherStep === "mq_gate" || gatherStep === "mq_answering"
                    || gatherStep === "se_answering"
                    ? "Choose an option above…"
                  : composerInputLocked || gatherStep === "lab_enter" || gatherStep === "reviewing"
                    ? "Choose an option above…"
                    : gatherStep === "intent" || gatherStep === "mq_medication"
                      || gatherStep === "nm_medication"
                      ? "Type to search, then pick a medication…"
                      : gatherStep === "age"
                        ? AGE_PLACEHOLDER
                        : helpIntent
                          ? "Type your reply…"
                          : "Or describe what you need…"
            }
            disabled={composerInputLocked}
          />
          <button
            className="primary-button"
            type="submit"
            disabled={
              composerInputLocked
              || (gatherStep === "intent" || gatherStep === "mq_medication"
                || gatherStep === "nm_medication"
                || mqOtherMedGate || gatherStep === "allergy_other"
                ? medSuggestions.length === 0
                : gatherStep === "age"
                  ? !input.trim() || parsePositiveAge(input) == null
                  : followUpNeedsOtherText
                    ? !input.trim()
                    : !input.trim())
            }
          >            {extracting ? "…" : running ? "…" : asking ? "…" : "Send"}
          </button>
        </form>
      </div>
      )}
      </section>
    </div>
  );
}

export default PatientHome;
