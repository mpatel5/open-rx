import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  autocompleteAllergyAllergens,
  autocompleteMedications,
  completeScreeningSession,
  declineScreeningOffer,
  declineScreeningSession,
  evaluateAdaptiveIntake,
  extractCase,
  extractMedicationsFile,
  fetchAllergyOptions,
  fetchCostplusOptions,
  getScreeningAvailability,
  startScreeningSession,
  submitScreeningResponse,
} from "../api";
import {
  labFieldsFromMissingLabs,
  mergeLabPanels,
} from "../lib/missingLabs";
import {
  adaptiveIntakePayload,
  allergyDisplayLabel,
  allergyRecordKey,
  applyLabDraftToProfile,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  flattenLabFields,
  followUpBlockLabel,
  labPanelsNeedWeight,
  labWhyForKey,
  mergeAllergyRecords,
  normalizeAllergyOptions,
  ensureCommonAllergyOptions,
  PICK_EXACT_DATE,
  profileWeightKg,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  reproductiveLabel,
} from "../lib/adaptiveIntake";
import {
  applyReproductiveIntakeSkip,
  pregnancyIntakeApplicable,
} from "../lib/pregnancyIntake.js";
import {
  costCatalogQueryName,
  loadCostplusDetail,
  needsFormChoice,
  needsStrengthChoice,
  strengthsForDetail,
} from "../lib/costIntakeForm";
import {
  medicationSuggestionLimit,
  medicationSuggestionsFromApiResponse,
  rememberMedicationNames,
  suggestionDisplay,
  suggestionName,
} from "../lib/medAutocomplete";
import {
  addMedicationToForm,
  allMedStrengthsConfirmed,
  answeredFollowUpQuestionIds,
  answeredFollowUpRows,
  applyFollowUpAnswer,
  applyReviewMedForm,
  applyReviewMedStrength,
  applyReviewMedStrengthSkip,
  clearFollowUpBlockAnswers,
  confirmMedStrength,
  emptyReviewForm,
  followUpAnswerBagKey,
  followUpCardKey,
  formatMedicationListSummary,
  medicationListItems,
  medicationNamesFromAnalysis,
  medFormCardKey,
  medFormCardName,
  medStrengthCardName,
  mergeExtractedIntoForm,
  nextFollowUpQuestion,
  otherMedicationListItems,
  parseReviewAge,
  removeMedicationFromForm,
  resetMedStrengthConfirmations,
  reviewMedStrengthDetail,
  reviewMedStrengthSummary,
  REVIEW_OB_CARE_OPTIONS,
  REVIEW_REPRODUCTIVE_OPTIONS,
  REVIEW_SEX_OPTIONS,
  reviewMedicationNames,
  reviewMedsNeedingStrengthIntake,
  reviewProfileFromForm,
  reviewFormFromProfile,
  setReviewMedStrengthDetail,
  visibleReviewCards,
  withReviewObCare,
} from "../lib/reviewIntakeForm";
import { patientFacingError } from "../lib/patientFacingError";
import {
  ensureGuestScreeningContextId,
  markScreeningDeclinedLocally,
  declineContextKey,
  saveScreeningSessionAccess,
} from "../lib/substanceScreening";
import {
  appendTapsAnswerRow,
  medicationSafetyContextForTaps,
  isTapsTextQuestion,
  tapsIntakeProgressLabel,
  tapsIntakeProgressPercent,
  tapsIntroCardId,
  tapsMonotonicProgressPercent,
  tapsProgressMetaFromNext,
  tapsQuestionIdFromCard,
  tapsScreeningCardId,
  TAPS_INSTRUMENT_ID,
} from "../lib/tapsIntake";
import {
  CardFrame,
  CardSearchInput,
  OptionButtons,
} from "./intake/IntakeCardPrimitives";
import FormProgressBar from "./FormProgressBar";

const STRENGTH_SKIP_OPTION = { id: "__skip__", label: "I'm not sure / skip" };

const PATIENT_CARD_COPY = {
  medications: {
    title: "Your medications",
    hint: "Search and add each medicine you take — or upload photos of your bottles or a PDF of your list.",
  },
  new_medication: {
    title: "New medication",
    hint: "Search and pick the medicine you recently started — or upload a photo or PDF of the prescription.",
  },
  age: { title: "Your age", hint: "Dosing and safety checks change with age." },
  sex: { title: "Your sex", hint: "Some medicine risks differ by sex." },
  reproductive: {
    title: "About you",
    hint: "Which of these best describes you right now?",
  },
  ob_care: {
    title: "OB-GYN",
    hint: "Are you currently under the care of an obstetrician (OB/GYN)?",
  },
  allergies: {
    title: "Medication allergies",
    hint: "Have you ever had an allergic or serious adverse reaction to any of the following? Select all that apply.",
  },
  labs: {
    title: "Recent lab results",
    hint: "Your medications' labeling recommends monitoring these labs. Enter what you know — leave the rest blank.",
  },
  taps_intro: {
    title: "Optional substance use screening",
    hint: "Based on your medicines, a short confidential screening (NIDA TAPS) may help your clinician. You can skip this.",
  },
  taps_confirm: {
    title: "Submit screening answers",
    hint: "Confirm to finish this optional screening. Results are not a diagnosis.",
  },
  submit: {
    title: "Ready to review",
    hint: "Check the answers above — tap any section to edit. Then run your review.",
  },
};

const CLINICIAN_CARD_COPY = {
  medications: {
    title: "Medications",
    hint: "Confirm the patient's medication list — search, extract from chart text, or upload a PDF/image.",
  },
  new_medication: {
    title: "New medication",
    hint: "Add the medicine recently started — search or upload a prescription image/PDF.",
  },
  age: { title: "Age", hint: "Used for dosing and geriatric safety checks." },
  sex: { title: "Sex", hint: "Pregnancy, lactation, and sex-specific labeling checks." },
  reproductive: {
    title: "Reproductive status",
    hint: "Which of these applies to this patient?",
  },
  ob_care: {
    title: "OB-GYN",
    hint: "Is the patient currently under obstetric (OB/GYN) care?",
  },
  allergies: {
    title: "Medication allergies",
    hint: "Document known allergic or serious adverse reactions. Select all that apply.",
  },
  labs: {
    title: "Labs",
    hint: "Enter available renal, hepatic, and monitoring labs — leave unknown values blank.",
  },
  taps_intro: {
    title: "Optional TAPS screening",
    hint: "Offer optional NIDA TAPS questions when medication-safety context is present. Patient may skip.",
  },
  taps_confirm: {
    title: "Confirm TAPS answers",
    hint: "Finish optional screening before running analysis.",
  },
  submit: {
    title: "Ready to analyze",
    hint: "Confirm the intake below, then run the clinical engine.",
  },
};

function cardCopyForAudience(audience) {
  return audience === "clinician" ? CLINICIAN_CARD_COPY : PATIENT_CARD_COPY;
}

const REVIEW_PROGRESS_BY_CARD = {
  new_medication: 8,
  medications: 12,
  age: 28,
  sex: 36,
  reproductive: 44,
  ob_care: 48,
  allergies: 56,
  followups_loading: 64,
  labs_loading: 72,
  labs: 78,
  taps_loading: 84,
  taps_intro: 86,
  taps_screening: 90,
  taps_confirm: 94,
  submit: 98,
};

function reviewProgressForCards(cards, reviewed, form = null, tapsFloor = 0) {
  if (reviewed) return { label: "Review complete", percent: 100 };
  const active = cards.find((card) => !card.complete) || cards[cards.length - 1];
  const id = active?.id || "medications";
  if (id.startsWith("followup:")) {
    // Keep follow-up band stable; avoid bouncing as more adaptive blocks appear.
    const followUpCards = cards.filter((card) => String(card.id).startsWith("followup:"));
    const doneCount = followUpCards.filter((card) => card.complete).length;
    const total = Math.max(followUpCards.length, 1);
    const percent = Math.min(78, 64 + Math.round((doneCount / total) * 12));
    return { label: "A few more questions", percent };
  }
  if (
    id.startsWith("taps:")
    || id === "taps_intro"
    || id === "taps_confirm"
    || id === "taps_loading"
    || id === tapsScreeningCardId()
  ) {
    return {
      label: tapsIntakeProgressLabel(form || {}),
      percent: tapsMonotonicProgressPercent(form || {}, tapsFloor),
    };
  }
  const labels = {
    new_medication: "New medication",
    medications: "Your medications",
    age: "About you",
    sex: "About you",
    reproductive: "About you",
    ob_care: "About you",
    allergies: "Medication allergies",
    followups_loading: "Personalizing your review",
    labs_loading: "Checking recommended labs",
    labs: "Recent lab results",
    taps_loading: "Checking optional screening",
    taps_intro: "Optional screening",
    taps_confirm: "Optional screening",
    taps_screening: "Optional screening",
    submit: "Final check",
  };
  return {
    label: labels[id] || "Medication review",
    percent: REVIEW_PROGRESS_BY_CARD[id] || 10,
  };
}

/**
 * Progressive intake form for "Review all of my medications".
 *
 * Renders a growing stack of form cards inside the chat thread. Exposes
 * `ingestFreeText(text)` so the chat composer can feed conversational input
 * through `/api/extract/case` into the same form.
 */
const ReviewIntakeFlow = forwardRef(function ReviewIntakeFlow(
  {
    initialMedications = [],
    initialNewMedication = null,
    initialLabs = null,
    initialProfile = null,
    missingLabs = [],
    mode = "review_all",
    audience = "patient",
    disabled = false,
    hidden = false,
    reviewed = false,
    onProfileChange,
    onSubmit,
  },
  ref
) {
  const CARD_COPY = cardCopyForAudience(audience);
  const collectMedStrengths = audience === "clinician";
  const includeTapsIntake = false;
  const submitRunLabel = audience === "clinician"
    ? "Run clinical analysis"
    : "Confirm and run my review";
  const submitRerunLabel = audience === "clinician" ? "Re-run analysis" : "Update my medication review";
  const [form, setForm] = useState(() => {
    if (initialProfile) {
      return reviewFormFromProfile(initialProfile, { collectMedStrengths: audience === "clinician" });
    }
    const base = emptyReviewForm(initialMedications, {
      newMedication: initialNewMedication,
    });
    const labs = initialLabs && typeof initialLabs === "object" ? initialLabs : {};
    const hasLabs = Object.keys(labs).length > 0;
    return hasLabs ? { ...base, labs, labsDone: true } : base;
  });
  const [editing, setEditing] = useState(null);
  const [followUpQueue, setFollowUpQueue] = useState(null);
  const [labPanels, setLabPanels] = useState(null);
  const [allergyOptions, setAllergyOptions] = useState([]);
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const [parsing, setParsing] = useState(false);
  const [tapsBusy, setTapsBusy] = useState(false);
  const [expandedTapsCard, setExpandedTapsCard] = useState(false);
  const [tapsFreeText, setTapsFreeText] = useState("");
  const tapsProgressFloorRef = useRef(0);
  const guestScreeningIdRef = useRef(null);
  if (!guestScreeningIdRef.current) {
    guestScreeningIdRef.current = ensureGuestScreeningContextId();
  }

  // Card-local drafts
  const [ageDraft, setAgeDraft] = useState("");
  const [labDraft, setLabDraft] = useState({});
  const [allergySelectedIds, setAllergySelectedIds] = useState([]);
  const [allergyOtherRecords, setAllergyOtherRecords] = useState([]);
  const [allergyListPick, setAllergyListPick] = useState([]);
  const [followUpMulti, setFollowUpMulti] = useState([]);
  const [followUpOtherText, setFollowUpOtherText] = useState(null);
  const [followUpDate, setFollowUpDate] = useState(null);
  const [followUpFreeText, setFollowUpFreeText] = useState("");

  const fileRef = useRef(null);
  const formRef = useRef(form);
  formRef.current = form;
  const medCatalogRef = useRef(new Map());
  const followUpFetchRef = useRef(null);
  const labFetchRef = useRef(null);
  const tapsEligibilityRef = useRef(null);
  const strengthOptionsReqRef = useRef(0);

  // Keep clinician drafts recoverable while the progressive form is being
  // completed. Previously the parent only received a profile on final submit,
  // so a draft could have a patient name but reopen with an empty medication
  // form. Debounce the snapshot to avoid writing on every keystroke.
  useEffect(() => {
    if (!onProfileChange) return undefined;
    const timer = window.setTimeout(() => {
      onProfileChange(reviewProfileFromForm(form, {
        collectMedStrengths,
        includeKnownStrengths: true,
      }));
    }, 350);
    return () => window.clearTimeout(timer);
  }, [form, collectMedStrengths, onProfileChange]);

  useEffect(() => {
    if (!initialLabs || typeof initialLabs !== "object") return;
    const entries = Object.entries(initialLabs).filter(([, value]) => value != null && value !== "");
    if (!entries.length) return;
    setForm((prev) => ({
      ...prev,
      labs: { ...(prev.labs || {}), ...Object.fromEntries(entries) },
      labsDone: true,
    }));
  }, [initialLabs]);

  const mergedLabPanels = useMemo(
    () => mergeLabPanels(
      labPanels,
      audience === "clinician" ? missingLabs : [],
    ),
    [audience, labPanels, missingLabs],
  );

  const cards = useMemo(
    () => visibleReviewCards(form, {
      followUpQueue,
      labPanels: mergedLabPanels,
      labPanelsLoading: labPanels === null,
      mode,
      collectMedStrengths,
      includeTapsIntake,
    }),
    [form, followUpQueue, mergedLabPanels, labPanels, mode, collectMedStrengths, includeTapsIntake]
  );
  const visibleIds = useMemo(() => cards.map((card) => card.id).join("|"), [cards]);
  const allergiesVisible = visibleIds.split("|").includes("allergies");
  const allMedications = useMemo(() => {
    const list = [];
    if (form.newMedication) list.push(form.newMedication);
    for (const name of form.medications || []) {
      if (!list.some((item) => item.toLowerCase() === name.toLowerCase())) list.push(name);
    }
    return list;
  }, [form.newMedication, form.medications]);
  const medsKey = allMedications.join("|");

  /** Answers changed upstream — adaptive follow-ups and labs must re-evaluate. */
  const invalidateAdaptive = useCallback(() => {
    setFollowUpQueue(null);
    setLabPanels(null);
    followUpFetchRef.current = null;
    labFetchRef.current = null;
    tapsEligibilityRef.current = null;
    setForm((prev) => ({
      ...prev,
      tapsEligibility: false,
      tapsStatus: "idle",
      tapsSessionId: null,
      tapsOwnerToken: null,
      tapsCurrentItems: [],
      tapsAnsweredRows: [],
      tapsPendingCount: 0,
      tapsVisibleTotal: 0,
      tapsReadyToComplete: false,
      tapsResult: null,
      tapsError: null,
    }));
    setExpandedTapsCard(false);
    setTapsFreeText("");
    tapsProgressFloorRef.current = 0;
  }, []);

  // Optional TAPS eligibility after follow-ups (patient take only).
  useEffect(() => {
    if (!includeTapsIntake) return undefined;
    if (followUpQueue === null) return undefined;
    if (!form.sex || !form.medsConfirmed) return undefined;
    if (form.tapsStatus && form.tapsStatus !== "idle" && form.tapsStatus !== "offered") {
      return undefined;
    }
    const meds = reviewMedicationNames(form);
    const safety = medicationSafetyContextForTaps(meds);
    const snapshotKey = JSON.stringify({ meds, sex: form.sex, safety });
    if (tapsEligibilityRef.current === snapshotKey) return undefined;
    tapsEligibilityRef.current = snapshotKey;
    let live = true;
    setForm((prev) => ({ ...prev, tapsEligibility: null, tapsError: null }));
    (async () => {
      try {
        if (!safety) {
          if (live) setForm((prev) => ({ ...prev, tapsEligibility: false }));
          return;
        }
        const availability = await getScreeningAvailability(TAPS_INSTRUMENT_ID);
        const eligible = Boolean(
          availability?.available
          && availability?.optional_screening_available !== false
          && (availability?.content_available !== false),
        );
        if (!live) return;
        setForm((prev) => ({
          ...prev,
          tapsEligibility: eligible,
          tapsStatus: eligible ? "offered" : "idle",
        }));
      } catch {
        if (live) setForm((prev) => ({ ...prev, tapsEligibility: false }));
      }
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [includeTapsIntake, followUpQueue, form.sex, form.medsConfirmed, form.medications, form.newMedication]);

  // Allergy chip options: DailyMed regimen questionnaire, fallback chips offline.
  useEffect(() => {
    if (!allergiesVisible || !allMedications.length) return undefined;
    let live = true;
    setAllergyOptions((prev) => (prev.length ? prev : recommendAllergyOptions(allMedications)));
    fetchAllergyOptions(allMedications)
      .then((result) => {
        if (!live) return;
        const normalized = ensureCommonAllergyOptions(result?.options, allMedications);
        if (normalized.length) setAllergyOptions(normalized);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allergiesVisible, medsKey]);

  // Adaptive follow-up queue — fetched once per profile snapshot.
  useEffect(() => {
    if (!visibleIds.split("|").includes("followups_loading")) return undefined;
    const snapshotKey = JSON.stringify(adaptiveIntakePayload(reviewProfileFromForm(form, { collectMedStrengths }), {
      answeredQuestionIds: answeredFollowUpQuestionIds(form),
    }));
    if (followUpFetchRef.current === snapshotKey) return undefined;
    followUpFetchRef.current = snapshotKey;
    let live = true;
    evaluateAdaptiveIntake(JSON.parse(snapshotKey))
      .then((result) => {
        if (!live) return;
        // Persist derived numeric labs except CrCl. Do not overwrite patient eGFR
        // with a calculated value during intake.
        if (result?.labs && typeof result.labs === "object") {
          const derived = {};
          for (const [key, value] of Object.entries(result.labs)) {
            if (key === "crcl" || key === "egfr") continue;
            if (typeof value === "number" && Number.isFinite(value)) derived[key] = value;
          }
          if (Object.keys(derived).length) {
            setForm((prev) => ({ ...prev, labs: { ...(prev.labs || {}), ...derived } }));
          }
        }
        setFollowUpQueue(Array.isArray(result?.follow_ups) ? result.follow_ups : []);
      })
      .catch(() => {
        if (live) setFollowUpQueue([]);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  // Lab panels — fetch once allergies are confirmed (clinician) or when the labs step opens.
  useEffect(() => {
    const shouldFetch = visibleIds.split("|").includes("labs_loading")
      || (audience === "clinician" && form.allergiesReviewed && labPanels === null);
    if (!shouldFetch) return undefined;
    const snapshotKey = JSON.stringify(adaptiveIntakePayload(reviewProfileFromForm(form, { collectMedStrengths }), {
      answeredQuestionIds: answeredFollowUpQuestionIds(form),
    }));
    if (labFetchRef.current === snapshotKey) return undefined;
    labFetchRef.current = snapshotKey;
    let live = true;
    evaluateAdaptiveIntake(JSON.parse(snapshotKey))
      .then((result) => {
        if (!live) return;
        const panels = (Array.isArray(result?.lab_panels) ? result.lab_panels : [])
          .map((panel) => ({
            id: panel.id,
            title: panel.title,
            labs: (panel.labs || [])
              .filter((lab) => lab?.key !== "crcl")
              .map((lab) => ({ ...lab, why: lab.why || labWhyForKey(lab.key) })),
          }))
          .filter((panel) => panel.labs.length > 0);
        setLabPanels(panels);
      })
      .catch(() => {
        if (live) setLabPanels([]);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  const loadMedStrengthOptions = useCallback(async (medications) => {
    const names = (medications || []).filter(Boolean);
    if (!names.length) return;
    const reqId = ++strengthOptionsReqRef.current;
    setForm((prev) => {
      let next = prev;
      for (const name of names) {
        next = setReviewMedStrengthDetail(next, name, {
          optionsStatus: "loading",
          form: undefined,
          strength: undefined,
          forms: [],
          strengths: [],
          skipped: false,
        });
      }
      return next;
    });

    const results = await Promise.all(
      names.map(async (name) => {
        try {
          const detail = await loadCostplusDetail(name, fetchCostplusOptions);
          return { name, detail };
        } catch {
          return {
            name,
            detail: {
              optionsStatus: "error",
              forms: [],
              strengths: [],
              skipped: false,
            },
          };
        }
      })
    );

    if (reqId !== strengthOptionsReqRef.current) return;

    setForm((prev) => {
      let next = prev;
      for (const { name, detail } of results) {
        next = setReviewMedStrengthDetail(next, name, detail);
        const existingStrength = String(prev.medStrengths?.[name] || "").trim();
        if (existingStrength) {
          next = applyReviewMedStrength(next, name, existingStrength);
        }
        if (!collectMedStrengths) {
          const loaded = reviewMedStrengthDetail(next, name);
          if (loaded.strength && !needsFormChoice(loaded) && !needsStrengthChoice(loaded)) {
            next = applyReviewMedStrength(next, name, loaded.strength);
            next = confirmMedStrength(next, name);
          }
        }
      }
      return next;
    });
  }, [collectMedStrengths]);

  const refreshMedStrengthAfterChoice = useCallback(async (name, { form: dosageForm, strength } = {}) => {
    const catalogName = costCatalogQueryName(name) || name;
    try {
      const options = await fetchCostplusOptions(catalogName, {
        ...(dosageForm ? { form: dosageForm } : {}),
        ...(strength ? { strength } : {}),
      });
      setForm((prev) => {
        let next = prev;
        if (dosageForm) next = applyReviewMedForm(next, name, dosageForm);
        if (strength) next = applyReviewMedStrength(next, name, strength);
        next = setReviewMedStrengthDetail(next, name, {
          forms: options?.forms || [],
          strengths: options?.strengths || [],
          optionsStatus: "ready",
          skipped: false,
        });
        const loaded = reviewMedStrengthDetail(next, name);
        if (!collectMedStrengths) {
          if (!loaded.strength) {
            if (options?.auto_strength) {
              next = applyReviewMedStrength(next, name, options.auto_strength);
            } else if ((options?.strengths || []).length === 1) {
              const only = options.strengths[0];
              next = applyReviewMedStrength(next, name, only.id || only.label);
            }
          }
          const refreshed = reviewMedStrengthDetail(next, name);
          if (refreshed.strength && !needsFormChoice(refreshed) && !needsStrengthChoice(refreshed)) {
            next = confirmMedStrength(next, name);
          }
        } else if (!loaded.strength) {
          if (options?.auto_strength) {
            next = applyReviewMedStrength(next, name, options.auto_strength);
          }
        }
        return next;
      });
    } catch {
      setForm((prev) => {
        let next = prev;
        if (dosageForm) next = applyReviewMedForm(next, name, dosageForm);
        if (strength) next = applyReviewMedStrength(next, name, strength);
        return next;
      });
    }
  }, [collectMedStrengths]);

  useEffect(() => {
    if (!collectMedStrengths) return undefined;
    if (!visibleIds.split("|").includes("strength_options_loading")) return undefined;
    void loadMedStrengthOptions(reviewMedsNeedingStrengthIntake(form));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds, collectMedStrengths, loadMedStrengthOptions]);

  // Prefill lab fields with values already known (derived or extracted).
  useEffect(() => {
    if (!visibleIds.split("|").includes("labs") || form.labsDone) return;
    setLabDraft((prev) => {
      if (Object.keys(prev).length) return prev;
      const draft = {};
      for (const field of flattenLabFields(mergedLabPanels || [])) {
        if (form.labs?.[field.key] != null) draft[field.key] = String(form.labs[field.key]);
      }
      return draft;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  const busy = disabled || fileBusy || parsing || tapsBusy;

  const ingestChartFile = useCallback(async (file) => {
    if (!file || busy) return;
    setCardError(null);
    setFileBusy(true);
    try {
      const analysis = await extractMedicationsFile(file);
      const names = medicationNamesFromAnalysis(analysis);
      if (!names.length) {
        const message = audience === "clinician"
          ? "Couldn't read medications from that file. Try a clearer chart export, or add meds manually."
          : "We couldn't read medication names from that file. Try a clearer photo, or search and add them below.";
        setCardError(message);
        return;
      }
      setForm((prev) => {
        let next = prev;
        for (const name of names) next = addMedicationToForm(next, name);
        return { ...next, medsConfirmed: true };
      });
      invalidateAdaptive();
    } catch (err) {
      setCardError(patientFacingError(err));
    } finally {
      setFileBusy(false);
    }
  }, [audience, busy, invalidateAdaptive]);

  useImperativeHandle(ref, () => ({
    /** Conversational input from the chat composer → structured form fields. */
    async ingestFreeText(text) {
      setParsing(true);
      try {
        const result = await extractCase(text);
        const { form: nextForm, captured } = mergeExtractedIntoForm(
          formRef.current,
          result?.extracted || {}
        );
        if (captured.length) {
          setForm(nextForm);
          invalidateAdaptive();
          setEditing(null);
          setCardError(null);
        } else {
          setCardError(
            "I couldn't pull structured details from that. "
            + "Use the form to search for each medicine, or upload a photo or PDF."
          );
        }
      } catch (err) {
        setCardError(patientFacingError(err));
      } finally {
        setParsing(false);
      }
    },
    ingestChartFile,
  }), [audience, ingestChartFile, invalidateAdaptive]);

  function activateEdit(cardId) {
    setCardError(null);
    if (cardId === "age") setAgeDraft(form.age != null ? String(form.age) : "");
    if (cardId === "allergies") {
      setAllergyOtherRecords([...(form.allergies || [])]);
      setAllergySelectedIds([]);
      setAllergyListPick([]);
    }
    if (cardId === "labs") {
      const draft = {};
      for (const field of flattenLabFields(mergedLabPanels || [])) {
        if (form.labs?.[field.key] != null) draft[field.key] = String(form.labs[field.key]);
      }
      setLabDraft(draft);
    }
    setEditing(cardId);
  }

  function completeCard(mutate, { invalidate = false } = {}) {
    setCardError(null);
    setForm((prev) => mutate(prev));
    if (invalidate) invalidateAdaptive();
    setEditing(null);
  }

  async function handleFileUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    await ingestChartFile(file);
  }

  async function fetchMedSuggestions(token) {
    const limit = medicationSuggestionLimit(token);
    try {
      const response = await autocompleteMedications(token, limit);
      const rows = medicationSuggestionsFromApiResponse(response, token, { limit });
      if (rows.length) {
        rememberMedicationNames(medCatalogRef.current, rows);
        return rows;
      }
    } catch {
      // API unavailable — no local drug catalog fallback.
    }
    return [];
  }

  async function fetchAllergySuggestions(token) {
    try {
      const response = await autocompleteAllergyAllergens(token, 8);
      const rows = (response?.suggestions || []).filter(Boolean);
      if (rows.length) return rows;
    } catch {
      // Fall back to medication search when RxNorm is unavailable.
    }
    try {
      const response = await autocompleteMedications(token, medicationSuggestionLimit(token));
      return (response?.suggestions || [])
        .map((item) => {
          if (!item) return null;
          if (typeof item === "string") {
            const name = item.trim();
            return name ? { normalized_name: name, reported_allergen: name, name } : null;
          }
          const name = String(item.name || item.display_name || "").trim();
          return name
            ? { normalized_name: name, reported_allergen: name, name }
            : null;
        })
        .filter(Boolean)
        .slice(0, 8);
    } catch {
      return [];
    }
  }

  // ---- Allergy card helpers -------------------------------------------------

  const allergyChips = allergyOptions.length
    ? allergyOptions
    : recommendAllergyOptions(allMedications);

  function toggleAllergyChip(option) {
    setCardError(null);
    if (option.kind === "nkda") {
      setAllergySelectedIds([]);
      setAllergyOtherRecords([]);
      setAllergyListPick([]);
      completeCard((prev) => ({
        ...prev,
        allergies: [],
        allergiesReviewed: true,
        allergyDetails: undefined,
        allergyDetailsByMed: undefined,
      }), { invalidate: true });
      return;
    }
    setAllergySelectedIds((prev) => (
      prev.includes(option.id)
        ? prev.filter((id) => id !== option.id)
        : [...prev, option.id]
    ));
  }

  function saveAllergySelection() {
    const selected = new Set(allergySelectedIds);
    const records = [];
    let listOption = null;
    for (const option of allergyChips) {
      if (!selected.has(option.id)) continue;
      if (option.kind === "other") continue;
      if (option.kind === "medication" && option.id === "current_list") {
        listOption = option;
        continue;
      }
      const record = option.kind === "class"
        ? buildLabelDerivedAllergyRecord(option)
        : {
          allergy: option.label,
          source: option.source || "regimen",
          input_method: "label_derived_option",
          concept_id: option.id,
        };
      if (record) records.push(record);
    }

    if (listOption) {
      const meds = (listOption.medications?.length ? listOption.medications : allMedications)
        .map((name) => String(name || "").trim())
        .filter(Boolean);
      if (meds.length === 1) {
        records.push({
          allergy: meds[0],
          source: "regimen",
          input_method: "label_derived_option",
          concept_id: allergyRecordKey(meds[0]),
        });
      } else if (!allergyListPick.length) {
        setCardError("Select which medication(s) from your list caused a reaction.");
        return;
      } else {
        for (const name of allergyListPick) {
          records.push({
            allergy: name,
            source: "regimen",
            input_method: "label_derived_option",
            concept_id: allergyRecordKey(name),
          });
        }
      }
    }

    const merged = mergeAllergyRecords(records, allergyOtherRecords);
    if (!merged.length) {
      setCardError("Select at least one option — or choose “No known drug allergies”.");
      return;
    }
    completeCard((prev) => ({
      ...prev,
      allergies: merged,
      allergiesReviewed: true,
    }), { invalidate: true });
  }

  // ---- Follow-up card helpers ----------------------------------------------

  function resetFollowUpDrafts() {
    setFollowUpMulti([]);
    setFollowUpOtherText(null);
    setFollowUpDate(null);
    setFollowUpFreeText("");
  }

  function answerFollowUpQuestion(item, question, value) {
    const medKey = followUpAnswerBagKey(item);
    completeCard((prev) => applyFollowUpAnswer(prev, medKey, question.id, value));
    resetFollowUpDrafts();
  }

  function saveFollowUpMulti(item, question) {
    if (!followUpMulti.length) return;
    if (question.id === "allergy_reaction" && followUpMulti.includes("Other")) {
      if (!String(followUpOtherText || "").trim()) {
        setFollowUpOtherText("");
        return;
      }
      const medKey = followUpAnswerBagKey(item);
      const description = followUpOtherText.trim();
      completeCard((prev) => applyFollowUpAnswer(
        applyFollowUpAnswer(prev, medKey, question.id, followUpMulti),
        medKey,
        "allergy_reaction_other",
        description
      ));
      resetFollowUpDrafts();
      return;
    }
    answerFollowUpQuestion(item, question, followUpMulti);
  }

  function toggleFollowUpMulti(question, option) {
    const exclusive = question.id === "allergy_emergency" && option === "No emergency treatment";
    setFollowUpMulti((prev) => {
      if (exclusive) return prev.includes(option) ? [] : [option];
      const base = question.id === "allergy_emergency"
        ? prev.filter((item) => item !== "No emergency treatment")
        : prev;
      return base.includes(option)
        ? base.filter((item) => item !== option)
        : [...base, option];
    });
  }

  // ---- Card rendering -------------------------------------------------------

  function renderNewMedicationCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.new_medication.title}
        hint={CARD_COPY.new_medication.hint}
        status={editing === "new_medication" ? "active" : card.status}
        summary={form.newMedication || ""}
        onEdit={() => activateEdit("new_medication")}
        disabled={busy}
      >
        <CardSearchInput
          placeholder="Type to search, then pick a medication…"
          ariaLabel="New medication search"
          disabled={busy}
          fetchSuggestions={fetchMedSuggestions}
          renderLabel={(item) => suggestionDisplay(item) || suggestionName(item)}
          onPick={(item) => {
            const name = suggestionName(item);
            if (!name) return;
            rememberMedicationNames(medCatalogRef.current, [name]);
            completeCard((prev) => {
              const nextConfirmed = { ...(prev.medStrengthConfirmed || {}) };
              delete nextConfirmed[name];
              return {
                ...prev,
                newMedication: name,
                newMedConfirmed: true,
                medStrengthConfirmed: nextConfirmed,
                medStrengths: {
                  ...(prev.medStrengths || {}),
                  [name]: prev.medStrengths?.[name] || "",
                },
                // Drop the new med from the "other" list if it was already there.
                medications: (prev.medications || []).filter(
                  (med) => med.toLowerCase() !== name.toLowerCase()
                ),
              };
            }, { invalidate: true });
          }}
        />
        <div className="intake-card-actions">
          <button
            type="button"
            className="intake-inline-action"
            disabled={busy}
            onClick={() => fileRef.current?.click()}
          >
            {fileBusy ? "Reading your file…" : "📎 Upload photos or a PDF"}
          </button>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
          hidden
          onChange={async (event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (!file || busy) return;
            setCardError(null);
            setFileBusy(true);
            try {
              const analysis = await extractMedicationsFile(file);
              const names = medicationNamesFromAnalysis(analysis);
              if (!names.length) {
                setCardError(
                  "We couldn't read medication names from that file. Try a clearer photo, or search and add them below."
                );
                return;
              }
              const [first, ...rest] = names;
              rememberMedicationNames(medCatalogRef.current, names);
              completeCard((prev) => {
                const nextConfirmed = { ...(prev.medStrengthConfirmed || {}) };
                delete nextConfirmed[first];
                let next = {
                  ...prev,
                  newMedication: first,
                  newMedConfirmed: true,
                  medStrengthConfirmed: nextConfirmed,
                  medStrengths: {
                    ...(prev.medStrengths || {}),
                    [first]: prev.medStrengths?.[first] || "",
                  },
                };
                for (const medName of rest) next = addMedicationToForm(next, medName);
                return next;
              }, { invalidate: true });
            } catch (err) {
              setCardError(patientFacingError(err));
            } finally {
              setFileBusy(false);
            }
          }}
        />
      </CardFrame>
    );
  }

  function renderMedicationsCard(card, step) {
    const isNewMedMode = mode === "new_med";
    const title = isNewMedMode ? "Your other medications" : CARD_COPY.medications.title;
    const hint = isNewMedMode
      ? "Add any other medicines you take (optional), then continue so we can check the new one with the rest of your regimen."
      : CARD_COPY.medications.hint;
    const medItems = isNewMedMode
      ? otherMedicationListItems(form, { includeStrengths: collectMedStrengths })
      : medicationListItems(form, { includeStrengths: collectMedStrengths });
    const summary = medItems.length
      ? (
        <ul className="intake-med-list">
          {medItems.map((item) => (
            <li key={item.name}>
              <span className="intake-med-name">{item.name}</span>
              {item.strength && (
                <span className="intake-med-strength">{item.strength}</span>
              )}
            </li>
          ))}
        </ul>
      )
      : (isNewMedMode ? "None — just the new medication" : "");
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={title}
        hint={hint}
        status={editing === "medications" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("medications")}
        disabled={busy}
      >
        {form.medications.length > 0 && (
          <div className="intake-chiprow" aria-label="Added medications">
            {form.medications.map((name) => {
              const strength = String(form.medStrengths?.[name] || "").trim();
              const label = collectMedStrengths && strength ? `${name} ${strength}` : name;
              return (
              <span key={name} className="intake-chip">
                {label}
                <button
                  type="button"
                  className="intake-chip-remove"
                  aria-label={`Remove ${label}`}
                  disabled={busy}
                  onClick={() => setForm((prev) => removeMedicationFromForm(prev, name))}
                >
                  ×
                </button>
              </span>
              );
            })}
          </div>
        )}
        <CardSearchInput
          placeholder="Type to search, then pick a medication…"
          ariaLabel="Medication search"
          disabled={busy}
          fetchSuggestions={fetchMedSuggestions}
          renderLabel={(item) => suggestionDisplay(item) || suggestionName(item)}
          onPick={(item) => {
            const name = suggestionName(item);
            if (!name) return;
            if (isNewMedMode && form.newMedication
              && name.toLowerCase() === form.newMedication.toLowerCase()) {
              setCardError("That medicine is already listed as the one you recently started.");
              return;
            }
            rememberMedicationNames(medCatalogRef.current, [name]);
            setForm((prev) => addMedicationToForm(prev, name));
          }}
        />
        <div className="intake-card-actions">
          {!isNewMedMode && (
            <button
              type="button"
              className="intake-inline-action"
              disabled={busy}
              onClick={() => fileRef.current?.click()}
            >
              {fileBusy ? "Reading your file…" : "📎 Upload photos or a PDF"}
            </button>
          )}
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy || (!isNewMedMode && !form.medications.length)}
            onClick={() => completeCard(
              (prev) => resetMedStrengthConfirmations({ ...prev, medsConfirmed: true }),
              { invalidate: editing === "medications" }
            )}
          >
            {editing === "medications"
              ? "Save medications"
              : (isNewMedMode
                ? (form.medications.length ? "That's my full list" : "No other medications")
                : "That's my full list")}
          </button>
        </div>
        {!isNewMedMode && (
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
            hidden
            onChange={handleFileUpload}
          />
        )}
      </CardFrame>
    );
  }

  function renderStrengthOptionsLoadingCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title="Checking available strengths…"
        hint="Looking up dosage forms and strengths from the Cost Plus catalog."
        status="active"
        disabled={busy}
      >
        <p className="muted">One moment…</p>
      </CardFrame>
    );
  }

  function renderMedFormCard(card, step) {
    const name = card.medName || medFormCardName(card.id);
    const detail = reviewMedStrengthDetail(form, name);
    const options = [
      ...(detail.forms || []).map((item) => ({
        id: item.id || item.label,
        label: item.label || item.id,
      })),
      STRENGTH_SKIP_OPTION,
    ];
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={`Form for ${name}`}
        hint="Pick the dosage form on the prescription bottle or label."
        status={editing === card.id ? "active" : card.status}
        summary={detail.skipped ? "Skipped" : detail.form}
        onEdit={() => {
          setForm((prev) => {
            const nextConfirmed = { ...(prev.medStrengthConfirmed || {}) };
            delete nextConfirmed[name];
            return setReviewMedStrengthDetail(
              { ...prev, medStrengthConfirmed: nextConfirmed },
              name,
              { form: undefined, strength: undefined, skipped: false },
            );
          });
          setEditing(card.id);
        }}
        disabled={busy}
      >
        <OptionButtons
          options={options}
          disabled={busy}
          selected={detail.form ? [detail.form] : []}
          onPick={(option) => {
            if (option.id === "__skip__") {
              setForm((prev) => confirmMedStrength(applyReviewMedStrengthSkip(prev, name), name));
              setEditing(null);
              return;
            }
            const dosageForm = option.id || option.label;
            setEditing(null);
            void refreshMedStrengthAfterChoice(name, { form: dosageForm });
          }}
        />
      </CardFrame>
    );
  }

  function renderMedStrengthCard(card, step) {
    const name = card.medName || medStrengthCardName(card.id);
    const detail = reviewMedStrengthDetail(form, name);
    const strengthOptions = strengthsForDetail(detail);
    const options = [
      ...strengthOptions.map((item) => ({
        id: item.id || item.label,
        label: item.label || item.id,
      })),
      STRENGTH_SKIP_OPTION,
    ];
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={`Strength for ${name}`}
        hint={
          detail.form
            ? `For ${detail.form} — pick the strength on your bottle or label.`
            : "Pick the strength on your prescription bottle or label."
        }
        status={editing === card.id ? "active" : card.status}
        summary={reviewMedStrengthSummary(form, name)}
        onEdit={() => {
          setForm((prev) => {
            let next = applyReviewMedStrength(prev, name, "");
            next = setReviewMedStrengthDetail(next, name, {
              strength: undefined,
              skipped: false,
            });
            const nextConfirmed = { ...(next.medStrengthConfirmed || {}) };
            delete nextConfirmed[name];
            return { ...next, medStrengthConfirmed: nextConfirmed };
          });
          setEditing(card.id);
        }}
        disabled={busy}
      >
        <OptionButtons
          options={options}
          disabled={busy}
          selected={detail.strength ? [detail.strength] : []}
          onPick={(option) => {
            if (option.id === "__skip__") {
              setForm((prev) => confirmMedStrength(applyReviewMedStrengthSkip(prev, name), name));
              setEditing(null);
              return;
            }
            const strength = option.id || option.label;
            setEditing(null);
            setForm((prev) => confirmMedStrength(applyReviewMedStrength(prev, name, strength), name));
          }}
        />
      </CardFrame>
    );
  }

  function renderAgeCard(card, step) {
    const valid = parseReviewAge(ageDraft) != null;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.age.title}
        hint={CARD_COPY.age.hint}
        status={editing === "age" ? "active" : card.status}
        summary={form.age != null ? `${form.age} years old` : ""}
        onEdit={() => activateEdit("age")}
        disabled={busy}
      >
        <form
          className="intake-field-row"
          onSubmit={(e) => {
            e.preventDefault();
            const age = parseReviewAge(ageDraft);
            if (age == null) return;
            completeCard((prev) => {
              const next = { ...prev, age };
              if (next.sex === "female" && !pregnancyIntakeApplicable(next)) {
                return applyReproductiveIntakeSkip(next);
              }
              return next;
            }, { invalidate: editing === "age" });
          }}
        >
          <input
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            placeholder="e.g. 68"
            aria-label="Your age"
            value={ageDraft}
            disabled={busy}
            onChange={(e) => setAgeDraft(e.target.value.replace(/\D/g, "").slice(0, 3))}
          />
          <button type="submit" className="primary-button intake-continue" disabled={busy || !valid}>
            Continue
          </button>
        </form>
      </CardFrame>
    );
  }

  function renderSexCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.sex.title}
        hint={null}
        status={editing === "sex" ? "active" : card.status}
        summary={form.sex ? form.sex[0].toUpperCase() + form.sex.slice(1) : ""}
        onEdit={() => activateEdit("sex")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.sex.hint}
          options={REVIEW_SEX_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard((prev) => {
            const next = { ...prev, sex: option.sex };
            if (option.sex === "male") {
              next.pregnant = false;
              next.breastfeeding = false;
              next.menopausal = null;
              next.reproductiveDone = false;
              next.obCare = null;
            } else if (!pregnancyIntakeApplicable({ ...prev, sex: "female" })) {
              return applyReproductiveIntakeSkip({ ...next, sex: "female" });
            } else if (prev.sex !== "female") {
              next.reproductiveDone = false;
              next.obCare = null;
            }
            return next;
          }, { invalidate: editing === "sex" })}
        />
      </CardFrame>
    );
  }

  function renderReproductiveCard(card, step) {
    const summary = reproductiveLabel({
      sex: form.sex,
      pregnant: form.pregnant,
      breastfeeding: form.breastfeeding,
      menopausal: form.menopausal,
    }) || "";
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.reproductive.title}
        hint={null}
        status={editing === "reproductive" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("reproductive")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.reproductive.hint}
          options={REVIEW_REPRODUCTIVE_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard((prev) => ({
            ...prev,
            pregnant: option.pregnant,
            breastfeeding: option.breastfeeding,
            menopausal: option.menopausal,
            reproductiveDone: true,
            // OB is re-asked whenever Pregnant or Breastfeeding is chosen.
            obCare: (option.pregnant || option.breastfeeding) ? null : prev.obCare,
          }), { invalidate: editing === "reproductive" })}
        />
      </CardFrame>
    );
  }

  function renderObCareCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.ob_care.title}
        hint={null}
        status={editing === "ob_care" ? "active" : card.status}
        summary={form.obCare || ""}
        onEdit={() => activateEdit("ob_care")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.ob_care.hint}
          options={REVIEW_OB_CARE_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard(
            (prev) => withReviewObCare(prev, option.label),
            { invalidate: editing === "ob_care" }
          )}
        />
      </CardFrame>
    );
  }

  function renderAllergiesCard(card, step) {
    const summary = form.allergiesReviewed
      ? (form.allergies.length
        ? form.allergies.map((item) => allergyDisplayLabel(item)).join(", ")
        : "No known drug allergies")
      : "";
    const otherSelected = allergySelectedIds.includes("other");
    const listOption = allergyChips.find((option) => option.id === "current_list");
    const listSelected = listOption && allergySelectedIds.includes("current_list");
    const listMeds = listSelected
      ? (listOption.medications?.length ? listOption.medications : allMedications)
      : [];
    const hasSelection = allergySelectedIds.some((id) => id !== "other")
      || allergyOtherRecords.length > 0;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.allergies.title}
        hint={null}
        status={editing === "allergies" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("allergies")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.allergies.hint}
          options={allergyChips}
          disabled={busy}
          selected={allergyChips
            .filter((option) => allergySelectedIds.includes(option.id))
            .map((option) => option.label)}
          onPick={toggleAllergyChip}
        />
        {listSelected && listMeds.length > 1 && (
          <div className="intake-subgroup">
            <OptionButtons
              prompt="Which medication(s) from your list caused a reaction? Select all that apply."
              options={listMeds}
              disabled={busy}
              selected={allergyListPick}
              onPick={(name) => setAllergyListPick((prev) => (
                prev.includes(name)
                  ? prev.filter((item) => item !== name)
                  : [...prev, name]
              ))}
            />
          </div>
        )}
        {otherSelected && (
          <div className="intake-subgroup">
            <p className="intake-subgroup-hint">
              Search for the medication, then pick a suggestion. If it isn't listed, save what you typed.
            </p>
            {allergyOtherRecords.length > 0 && (
              <div className="intake-chiprow">
                {allergyOtherRecords.map((record) => {
                  const label = allergyDisplayLabel(record);
                  return (
                    <span key={allergyRecordKey(record)} className="intake-chip">
                      {label}
                      <button
                        type="button"
                        className="intake-chip-remove"
                        aria-label={`Remove ${label}`}
                        disabled={busy}
                        onClick={() => setAllergyOtherRecords((prev) => prev.filter(
                          (item) => allergyRecordKey(item) !== allergyRecordKey(record)
                        ))}
                      >
                        ×
                      </button>
                    </span>
                  );
                })}
              </div>
            )}
            <CardSearchInput
              placeholder="Type to search allergies…"
              ariaLabel="Allergy search"
              disabled={busy}
              fetchSuggestions={fetchAllergySuggestions}
              renderLabel={(item) => allergyDisplayLabel(item) || item.name}
              onPick={(item, typed) => {
                const record = buildRxNormAllergyRecord(item, { typedText: typed });
                if (record) {
                  setAllergyOtherRecords((prev) => mergeAllergyRecords(prev, [record]));
                }
              }}
              emptyAction={{
                label: "I can't find it — save as typed",
                onSave: (text) => {
                  const record = buildPatientReportedAllergyRecord(text);
                  if (record) {
                    setAllergyOtherRecords((prev) => mergeAllergyRecords(prev, [record]));
                  }
                },
              }}
            />
          </div>
        )}
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy || !hasSelection}
            onClick={saveAllergySelection}
          >
            Continue
          </button>
        </div>
      </CardFrame>
    );
  }

  function renderFollowUpCard(card, step) {
    const item = card.followUp;
    const isEditing = editing === card.id;
    const question = nextFollowUpQuestion(item, form.medFollowUps);
    const rows = answeredFollowUpRows(item, form.medFollowUps);
    const summary = rows.map((row) => row.display).join(" · ");
    const title = `${followUpBlockLabel(item)} — a few details`;

    let body = null;
    if (question) {
      const options = question.id === "allergy_reaction" && !(question.options || []).length
        ? recommendAllergyReactionOptions(form.allergies)
        : (question.options || []);
      const isDate = question.type === "date" || followUpDate === question.id;
      const needsOther = question.id === "allergy_reaction" && followUpOtherText !== null;

      if (needsOther) {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <form
              className="intake-field-row"
              onSubmit={(e) => {
                e.preventDefault();
                saveFollowUpMulti(item, question);
              }}
            >
              <input
                type="text"
                placeholder="Describe your reaction…"
                aria-label="Describe your reaction"
                value={followUpOtherText}
                disabled={busy}
                onChange={(e) => setFollowUpOtherText(e.target.value)}
              />
              <button
                type="submit"
                className="primary-button intake-continue"
                disabled={busy || !String(followUpOtherText || "").trim()}
              >
                Continue
              </button>
            </form>
          </>
        );
      } else if (isDate) {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <div className="intake-field-row">
              <input
                type="date"
                aria-label={question.prompt}
                max={new Date().toISOString().slice(0, 10)}
                value={followUpFreeText}
                disabled={busy}
                onChange={(e) => setFollowUpFreeText(e.target.value)}
              />
              <button
                type="button"
                className="primary-button intake-continue"
                disabled={busy || !followUpFreeText.trim()}
                onClick={() => answerFollowUpQuestion(item, question, followUpFreeText.trim())}
              >
                Continue
              </button>
            </div>
          </>
        );
      } else if (options.length && question.multi) {
        body = (
          <>
            <OptionButtons
              prompt={question.prompt}
              options={options}
              disabled={busy}
              selected={followUpMulti}
              onPick={(option) => toggleFollowUpMulti(question, option)}
            />
            <div className="intake-card-actions">
              <button
                type="button"
                className="primary-button intake-continue"
                disabled={busy || !followUpMulti.length}
                onClick={() => saveFollowUpMulti(item, question)}
              >
                Continue
              </button>
            </div>
          </>
        );
      } else if (options.length) {
        body = (
          <OptionButtons
            prompt={question.prompt}
            options={options}
            disabled={busy}
            onPick={(option) => {
              if (
                option === PICK_EXACT_DATE
                && (question.id === "start_date" || question.id === "last_dose")
              ) {
                setFollowUpDate(question.id);
                setFollowUpFreeText("");
                return;
              }
              answerFollowUpQuestion(item, question, option);
            }}
          />
        );
      } else {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <form
              className="intake-field-row"
              onSubmit={(e) => {
                e.preventDefault();
                const text = followUpFreeText.trim();
                if (text) answerFollowUpQuestion(item, question, text);
              }}
            >
              <input
                type="text"
                placeholder="Type your answer…"
                aria-label={question.prompt}
                value={followUpFreeText}
                disabled={busy}
                onChange={(e) => setFollowUpFreeText(e.target.value)}
              />
              <button
                type="submit"
                className="primary-button intake-continue"
                disabled={busy || !followUpFreeText.trim()}
              >
                Continue
              </button>
            </form>
          </>
        );
      }
    }

    return (
      <CardFrame
        key={card.id}
        step={step}
        title={title}
        hint={null}
        status={isEditing ? "active" : card.status}
        summary={summary}
        onEdit={() => {
          resetFollowUpDrafts();
          setForm((prev) => clearFollowUpBlockAnswers(prev, item));
          activateEdit(card.id);
        }}
        disabled={busy}
      >
        {rows.length > 0 && (
          <ul className="intake-answered-list">
            {rows.map((row) => (
              <li key={row.question.id}>
                <span className="intake-answered-q">{row.question.prompt}</span>
                <span className="intake-answered-a">{row.display}</span>
              </li>
            ))}
          </ul>
        )}
        {body}
      </CardFrame>
    );
  }

  function renderLabsCard(card, step) {
    const fields = flattenLabFields(mergedLabPanels || []);
    const entered = Object.entries(form.labs || {})
      .filter(([key, value]) => value != null && value !== ""
        && fields.some((field) => field.key === key));
    const weightKg = profileWeightKg(form);
    const summaryBits = [
      ...entered.map(([key, value]) => {
        const field = fields.find((item) => item.key === key);
        const unit = field?.unit ? ` ${field.unit}` : "";
        return `${field?.label || key} ${value}${unit}`;
      }),
      ...(weightKg != null ? [`Weight ${weightKg} kg`] : []),
    ];
    const summary = form.labsDone
      ? (summaryBits.length ? summaryBits.join(" · ") : "Skipped")
      : "";
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.labs.title}
        hint={CARD_COPY.labs.hint}
        status={editing === "labs" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("labs")}
        disabled={busy}
      >
        <div className="intake-lab-grid">
          {fields.map((field) => (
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
                value={labDraft[field.key] ?? ""}
                disabled={busy}
                placeholder={field.label}
                onChange={(e) => setLabDraft((prev) => ({ ...prev, [field.key]: e.target.value }))}
              />
            </label>
          ))}
        </div>
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy}
            onClick={() => {
              setLabDraft({});
              completeCard((prev) => ({ ...prev, labsDone: true }));
            }}
          >
            Continue without labs
          </button>
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy}
            onClick={async () => {
              const nextForm = applyLabDraftToProfile(form, labDraft);
              // After creatinine, re-check for weight needed for CrCl.
              if (
                nextForm.labs?.creatinine != null
                && profileWeightKg(nextForm) == null
              ) {
                try {
                  const result = await evaluateAdaptiveIntake(
                    adaptiveIntakePayload(reviewProfileFromForm(nextForm, { collectMedStrengths }), {
                      answeredQuestionIds: answeredFollowUpQuestionIds(nextForm),
                    })
                  );
                  const panels = (Array.isArray(result?.lab_panels) ? result.lab_panels : [])
                    .map((panel) => ({
                      id: panel.id,
                      title: panel.title,
                      labs: (panel.labs || [])
                        .filter((lab) => lab?.key !== "crcl")
                        .map((lab) => ({ ...lab, why: lab.why || labWhyForKey(lab.key) })),
                    }))
                    .filter((panel) => panel.labs.length > 0);
                  if (labPanelsNeedWeight(panels, nextForm)) {
                    setLabPanels(panels);
                    setLabDraft({});
                    setForm({ ...nextForm, labsDone: false });
                    setCardError(
                      "Enter weight (kg) to estimate creatinine clearance, or continue without labs."
                    );
                    return;
                  }
                } catch {
                  // Fall through to save if re-check fails.
                }
              }
              setLabDraft({});
              setCardError("");
              completeCard(() => ({ ...nextForm, labsDone: true }));
            }}
          >
            Save lab results
          </button>
        </div>
      </CardFrame>
    );
  }

  function renderLoadingCard(card, step, label) {
    return (
      <CardFrame key={card.id} step={step} title={label} status="active" disabled>
        <p className="intake-loading" role="status">
          <span className="intake-loading-dot" aria-hidden="true" />
          Checking medication labeling…
        </p>
      </CardFrame>
    );
  }

  async function finishTapsSession(sessionId, ownerToken, extra = {}) {
    if ((formRef.current || {}).tapsStatus === "skipped") return;
    const payload = await completeScreeningSession({
      sessionId,
      ownerToken,
      finalConfirmation: true,
    });
    setForm((prev) => {
      if (prev.tapsStatus === "skipped") return prev;
      return {
        ...prev,
        ...extra,
        tapsStatus: "completed",
        tapsReadyToComplete: false,
        tapsCurrentItems: [],
        tapsPendingCount: 0,
        tapsSessionId: sessionId,
        tapsOwnerToken: ownerToken,
        tapsResult: payload.screening_result || null,
        tapsError: null,
      };
    });
    setExpandedTapsCard(true);
  }

  async function handleTapsStart() {
    if (tapsBusy || !form.sex) return;
    setTapsBusy(true);
    setCardError(null);
    try {
      const payload = await startScreeningSession({
        instrumentId: TAPS_INSTRUMENT_ID,
        guestSessionId: guestScreeningIdRef.current,
        consentOrAcknowledgment: true,
        demographicSex: form.sex,
      });
      const sessionId = payload.session?.session_id;
      const ownerToken = payload.owner_token;
      if (sessionId && ownerToken) {
        saveScreeningSessionAccess(sessionId, {
          ownerToken,
          instrumentId: TAPS_INSTRUMENT_ID,
        });
      }
      const nextItems = payload.next?.items || [];
      const progressMeta = tapsProgressMetaFromNext(payload.next, 0);
      const ready = Boolean(payload.next?.complete) || nextItems.length === 0;
      if (ready && sessionId && ownerToken) {
        await finishTapsSession(sessionId, ownerToken);
        return;
      }
      setForm((prev) => ({
        ...prev,
        tapsStatus: "in_progress",
        tapsSessionId: sessionId,
        tapsOwnerToken: ownerToken,
        tapsCurrentItems: nextItems,
        tapsAnsweredRows: [],
        tapsReadyToComplete: false,
        tapsError: null,
        ...progressMeta,
      }));
      setExpandedTapsCard(false);
      setTapsFreeText("");
    } catch (err) {
      setCardError(patientFacingError(err));
      setForm((prev) => ({ ...prev, tapsEligibility: false, tapsStatus: "skipped" }));
    } finally {
      setTapsBusy(false);
    }
  }

  function handleTapsEdit() {
    const latest = formRef.current || form;
    const sessionId = latest.tapsSessionId;
    const ownerToken = latest.tapsOwnerToken;
    setTapsBusy(false);
    setCardError(null);
    setTapsFreeText("");
    setExpandedTapsCard(false);
    setEditing(null);
    tapsProgressFloorRef.current = 0;
    setForm((prev) => ({
      ...prev,
      tapsEligibility: true,
      tapsStatus: "offered",
      tapsSessionId: null,
      tapsOwnerToken: null,
      tapsCurrentItems: [],
      tapsAnsweredRows: [],
      tapsPendingCount: 0,
      tapsVisibleTotal: 0,
      tapsReadyToComplete: false,
      tapsResult: null,
      tapsError: null,
    }));
    if (sessionId && ownerToken) {
      void declineScreeningSession({ sessionId, ownerToken }).catch(() => {});
    }
  }

  function handleTapsSkip() {
    // Always allow exit — even while a request is in flight.
    setTapsBusy(false);
    setCardError(null);
    setTapsFreeText("");
    const latest = formRef.current || form;
    const sessionId = latest.tapsSessionId;
    const ownerToken = latest.tapsOwnerToken;
    const contextKey = declineContextKey({
      instrumentId: TAPS_INSTRUMENT_ID,
      guestSessionId: guestScreeningIdRef.current,
    });
    markScreeningDeclinedLocally(contextKey);
    setForm((prev) => ({
      ...prev,
      tapsStatus: "skipped",
      tapsCurrentItems: [],
      tapsReadyToComplete: false,
      tapsPendingCount: 0,
      tapsResult: null,
      tapsError: null,
    }));
    setExpandedTapsCard(false);
    if (sessionId && ownerToken) {
      void declineScreeningSession({ sessionId, ownerToken }).catch(() => {});
    } else {
      void declineScreeningOffer({
        instrumentId: TAPS_INSTRUMENT_ID,
        guestSessionId: guestScreeningIdRef.current,
      }).catch(() => {});
    }
  }

  async function handleTapsAnswer(question, value) {
    if (tapsBusy || !form.tapsSessionId || !form.tapsOwnerToken || !question) return;
    const sessionId = form.tapsSessionId;
    const ownerToken = form.tapsOwnerToken;
    const responseValue = typeof value === "object" && value != null
      ? (value.id ?? value.value ?? value)
      : value;
    setTapsBusy(true);
    setCardError(null);
    try {
      const payload = await submitScreeningResponse({
        sessionId,
        ownerToken,
        questionId: question.question_id || question.id,
        response: responseValue,
      });
      const nextItems = payload.next?.items || [];
      if ((formRef.current || {}).tapsStatus === "skipped") return;
      const answeredRows = appendTapsAnswerRow(
        (formRef.current || form).tapsAnsweredRows,
        question,
        responseValue,
      );
      const progressMeta = tapsProgressMetaFromNext(payload.next, answeredRows.length);
      if (payload.next?.complete || !nextItems.length) {
        setTapsFreeText("");
        await finishTapsSession(sessionId, ownerToken, {
          tapsAnsweredRows: answeredRows,
          ...progressMeta,
        });
      } else {
        setTapsFreeText("");
        setForm((prev) => {
          if (prev.tapsStatus === "skipped") return prev;
          return {
            ...prev,
            tapsAnsweredRows: answeredRows,
            tapsCurrentItems: nextItems,
            tapsReadyToComplete: false,
            ...progressMeta,
          };
        });
      }
    } catch (err) {
      setCardError(patientFacingError(err));
    } finally {
      setTapsBusy(false);
    }
  }

  async function handleTapsConfirm() {
    if (tapsBusy || !form.tapsSessionId || !form.tapsOwnerToken) return;
    setTapsBusy(true);
    setCardError(null);
    try {
      await finishTapsSession(form.tapsSessionId, form.tapsOwnerToken);
    } catch (err) {
      setCardError(patientFacingError(err));
    } finally {
      setTapsBusy(false);
    }
  }

  function tapsAnsweredList(rows) {
    if (!rows?.length) return null;
    return (
      <ol className="intake-answered-list taps-qa-thread" aria-label="Screening answers so far">
        {rows.map((row, index) => (
          <li key={row.questionId || `taps-answer-${index}`} className="taps-qa-pair">
            <p className="intake-answered-q">{row.prompt}</p>
            <p className="intake-answered-a">{row.display}</p>
          </li>
        ))}
      </ol>
    );
  }

  function tapsSummaryText(card) {
    if (card.tapsSkipped) return "Skipped";
    const rows = card.tapsAnsweredRows || form.tapsAnsweredRows || [];
    if (!rows.length) {
      return card.tapsCompleted || form.tapsStatus === "completed"
        ? "Screening completed"
        : "";
    }
    if (rows.length === 1) return rows[0].display;
    return `${rows.length} answers`;
  }

  function renderTapsIntroCard(card, step) {
    const active = card.status === "active" || editing === card.id;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.taps_intro.title}
        hint={CARD_COPY.taps_intro.hint}
        status={active ? "active" : card.status}
        disabled={disabled || fileBusy || parsing}
      >
        {active ? (
          <div className="intake-card-actions" role="group" aria-label="Optional screening actions">
            <button
              type="button"
              className="primary-button intake-continue"
              disabled={tapsBusy}
              onClick={handleTapsStart}
            >
              {tapsBusy ? "Starting…" : "Start screening"}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={handleTapsSkip}
            >
              Not now
            </button>
          </div>
        ) : (
          <p className="muted">Optional screening offered</p>
        )}
      </CardFrame>
    );
  }

  function renderTapsScreeningCard(card, step) {
    const question = card.tapsQuestion || (form.tapsCurrentItems || [])[0] || null;
    const rows = card.tapsAnsweredRows || form.tapsAnsweredRows || [];
    const complete = card.status === "complete" || card.tapsCompleted || card.tapsSkipped;
    const active = !complete && (card.status === "active" || editing === card.id);
    const progress = card.tapsProgress;
    const progressHint = progress?.pending
      ? `${progress.pending} left`
      : (progress?.answered ? `${progress.answered} answered` : null);
    const prompt = question?.prompt || question?.text || "Screening question";
    const options = (question?.answer_options || question?.options || []).map((option) => ({
      id: option.value || option.id,
      label: option.label || option.value || option.id,
    }));
    const textQuestion = isTapsTextQuestion(question);
    const commentsLabel = question?.presentation?.comments_label || "Your answer";
    const summary = tapsSummaryText(card);

    return (
      <CardFrame
        key={card.id}
        step={step}
        title="Optional substance use screening"
        hint={null}
        status={active ? "active" : card.status}
        summary={complete ? summary : ""}
        expanded={complete ? expandedTapsCard : null}
        onToggleExpand={complete ? (() => setExpandedTapsCard((open) => !open)) : null}
        onEdit={complete ? handleTapsEdit : null}
        disabled={disabled || fileBusy || parsing}
      >
        {progressHint && active ? (
          <p className="muted taps-qa-progress" aria-live="polite">{progressHint}</p>
        ) : null}

        {/* Past turns: question, then answer, then next question… */}
        {tapsAnsweredList(rows)}

        {/* Current turn: question, then answer controls */}
        {active && question ? (
          <div className="taps-qa-pair taps-qa-pair--current" aria-current="step">
            <p className="intake-current-q">{prompt}</p>
            {textQuestion ? (
              <div className="intake-choice-block">
                <label className="lab-enter-field">
                  <span className="muted">{commentsLabel}</span>
                  <input
                    type="text"
                    value={tapsFreeText}
                    disabled={tapsBusy}
                    placeholder="Type the drug name(s), or leave blank"
                    aria-label={prompt}
                    onChange={(event) => setTapsFreeText(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        void handleTapsAnswer(question, tapsFreeText.trim());
                      }
                    }}
                  />
                </label>
                <div className="intake-card-actions" role="group" aria-label="Free-text screening actions">
                  <button
                    type="button"
                    className="primary-button intake-continue"
                    disabled={tapsBusy}
                    onClick={() => void handleTapsAnswer(question, tapsFreeText.trim())}
                  >
                    {tapsBusy ? "Saving…" : "Continue"}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={tapsBusy}
                    onClick={() => void handleTapsAnswer(question, "")}
                  >
                    Skip question
                  </button>
                </div>
              </div>
            ) : (
              <OptionButtons
                options={options}
                disabled={tapsBusy}
                onPick={(option) => handleTapsAnswer(question, option.id || option)}
              />
            )}
            <div className="intake-card-actions" role="group" aria-label="Leave optional screening">
              <button
                type="button"
                className="secondary-button"
                onClick={handleTapsSkip}
              >
                Not now
              </button>
            </div>
          </div>
        ) : null}
        {complete && !rows.length && card.tapsSkipped ? (
          <p className="muted">You skipped this optional screening.</p>
        ) : null}
      </CardFrame>
    );
  }

  function renderTapsConfirmCard(card, step) {
    const active = card.status === "active" || editing === card.id;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.taps_confirm.title}
        hint={CARD_COPY.taps_confirm.hint}
        status={active ? "active" : card.status}
        disabled={disabled || fileBusy || parsing}
      >
        {active ? (
          <div className="intake-card-actions">
            <button
              type="button"
              className="primary-button intake-continue"
              disabled={tapsBusy}
              onClick={handleTapsConfirm}
            >
              {tapsBusy ? "Finishing…" : "Finish screening"}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={handleTapsSkip}
            >
              Not now
            </button>
          </div>
        ) : null}
      </CardFrame>
    );
  }

  function renderTapsLoadingCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title="Optional screening"
        status="active"
        disabled={disabled || fileBusy || parsing}
      >
        <p className="intake-loading" role="status">
          <span className="intake-loading-dot" aria-hidden="true" />
          {form.tapsStatus === "in_progress"
            ? "Saving your answers…"
            : "Checking optional screening…"}
        </p>
        {form.tapsStatus === "in_progress" || form.tapsStatus === "offered" ? (
          <div className="intake-card-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={handleTapsSkip}
            >
              Not now
            </button>
          </div>
        ) : null}
      </CardFrame>
    );
  }

  function editSummaryCard(cardId) {
    if (cardId === tapsScreeningCardId()) {
      handleTapsEdit();
      return;
    }
    const target = cards.find((card) => card.id === cardId);
    if (target?.followUp) {
      resetFollowUpDrafts();
      setForm((prev) => clearFollowUpBlockAnswers(prev, target.followUp));
    }
    activateEdit(cardId);
  }

  function renderSubmitCard(card, step) {
    const isPatient = audience === "patient";
    const medicationSummary = formatMedicationListSummary(form, { includeStrengths: collectMedStrengths })
      || allMedications.join(", ")
      || "None added";
    const summaryItems = isPatient ? [
      {
        id: "medications",
        label: mode === "new_med" ? "New and current medications" : "Medications",
        value: medicationSummary,
        editId: mode === "new_med" ? "new_medication" : "medications",
      },
      {
        id: "age",
        label: "Age",
        value: form.age != null ? `${form.age} years old` : "Not provided",
        editId: "age",
      },
      {
        id: "sex",
        label: "Sex",
        value: form.sex ? form.sex[0].toUpperCase() + form.sex.slice(1) : "Not provided",
        editId: "sex",
      },
    ] : [];

    if (isPatient && form.sex === "female") {
      summaryItems.push({
        id: "reproductive",
        label: "About you",
        value: [
          reproductiveLabel({
            sex: form.sex,
            pregnant: form.pregnant,
            breastfeeding: form.breastfeeding,
            menopausal: form.menopausal,
          }),
          form.obCare ? `OB care: ${form.obCare}` : null,
        ].filter(Boolean).join(" · ") || "Not provided",
        editId: "reproductive",
      });
    }

    if (isPatient) {
      summaryItems.push({
        id: "allergies",
        label: "Medication allergies",
        value: form.allergiesReviewed
          ? (form.allergies.length
            ? form.allergies.map((item) => allergyDisplayLabel(item)).join(", ")
            : "No known drug allergies")
          : "Not reviewed",
        editId: "allergies",
      });

      const labFields = flattenLabFields(mergedLabPanels || labPanels || []);
      const labValues = labFields
        .filter((field) => form.labs?.[field.key] != null && form.labs[field.key] !== "")
        .map((field) => `${field.label}: ${form.labs[field.key]}${field.unit ? ` ${field.unit}` : ""}`);
      if (labFields.length) {
        summaryItems.push({
          id: "labs",
          label: "Recent lab results",
          value: labValues.length ? labValues.join(" · ") : "None provided",
          editId: "labs",
        });
      }

      for (const item of followUpQueue || []) {
        const rows = answeredFollowUpRows(item, form.medFollowUps);
        if (!rows.length) continue;
        summaryItems.push({
          id: followUpCardKey(item),
          label: followUpBlockLabel(item),
          value: rows.map((row) => row.display).join(" · "),
          editId: followUpCardKey(item),
        });
      }

      if (form.tapsStatus === "completed" || form.tapsStatus === "skipped") {
        const tapsRows = form.tapsAnsweredRows || [];
        summaryItems.push({
          id: tapsScreeningCardId(),
          label: "Optional screening",
          value: form.tapsStatus === "skipped"
            ? "Skipped"
            : (tapsRows.length
              ? tapsRows.map((row) => row.display).join(" · ")
              : "Completed"),
          editId: tapsScreeningCardId(),
        });
      }
    }

    return (
      <CardFrame
        key={card.id}
        step={step}
        title={reviewed
          ? (audience === "clinician" ? "Update intake" : "Update your review")
          : CARD_COPY.submit.title}
        hint={
          reviewed
            ? (audience === "clinician"
              ? "Edit any section above, then re-run the clinical engine."
              : "Edit any section above, then run the review again with your updated answers.")
            : CARD_COPY.submit.hint
        }
        status="active"
        disabled={busy}
      >
        {isPatient && summaryItems.length > 0 && (
          <div className="review-ready-summary" aria-label="Review your information">
            <div className="review-ready-heading">
              <p className="review-ready-kicker">Review your information</p>
              <p>Make sure everything looks right before OpenRx begins the analysis.</p>
            </div>
            <div className="review-ready-list" role="list">
              {summaryItems.map((item) => (
                <div key={item.id} className="review-ready-row" role="listitem">
                  <div className="review-ready-copy">
                    <span className="review-ready-label">{item.label}</span>
                    <span className="review-ready-value">{item.value}</span>
                  </div>
                  {item.editId && (
                    <button
                      type="button"
                      className="review-ready-edit"
                      disabled={busy}
                      aria-label={`Edit ${item.label}`}
                      onClick={() => editSummaryCard(item.editId)}
                    >
                      Edit
                    </button>
                  )}
                </div>
              ))}
            </div>
            <div className="review-ready-control-note">
              <span aria-hidden="true">✓</span>
              <p>You stay in control. OpenRx will only start the review after you confirm below.</p>
            </div>
          </div>
        )}
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue intake-submit"
            disabled={busy || editing != null}
            onClick={() => onSubmit?.(reviewProfileFromForm(form, { collectMedStrengths }))}
          >
            {reviewed ? submitRerunLabel : submitRunLabel}
          </button>
        </div>
      </CardFrame>
    );
  }

  const completedCount = cards.filter((card) => card.complete).length;
  const activeCardId = cards.find((card) => !card.complete)?.id;
  const onTapsStep = Boolean(
    activeCardId === tapsScreeningCardId()
    || activeCardId === "taps_intro"
    || activeCardId === "taps_confirm"
    || activeCardId === "taps_loading"
    || (activeCardId && String(activeCardId).startsWith("taps:")),
  );
  const reviewProgress = reviewProgressForCards(
    cards,
    reviewed,
    form,
    onTapsStep ? tapsProgressFloorRef.current : 0,
  );
  if (onTapsStep && reviewProgress.percent >= tapsProgressFloorRef.current) {
    tapsProgressFloorRef.current = reviewProgress.percent;
  }
  const tapsProgressDetail = onTapsStep ? reviewProgress.label : null;

  return (
    <div
      className={[
        "intake-form-stack",
        reviewed ? "intake-form-stack--reviewed" : "",
        audience === "patient" && cards.at(-1)?.id === "submit" ? "intake-form-stack--ready" : "",
        // Screen-only hide while the engine runs. Print CSS overrides this so
        // filled summaries still appear on the provider handout.
        hidden ? "intake-form-stack--screen-hide" : "",
      ].filter(Boolean).join(" ")}
      aria-label={mode === "new_med" ? "New medication review form" : "Medication review form"}
      aria-busy={busy}
    >
      {reviewed ? (
        <p className={audience === "patient" ? "review-form-retained" : "intake-form-progress muted"}>
          {audience === "clinician"
            ? "Intake answers remain editable — update any section, then re-run the analysis."
            : "Your answers are still here — tap a section to edit, then update the review."}
        </p>
      ) : audience === "patient" ? (
        <FormProgressBar
          title="Medication review"
          phaseLabel={reviewProgress.label}
          percent={reviewProgress.percent}
          detail={
            tapsProgressDetail
            || (completedCount
              ? `${completedCount} section${completedCount === 1 ? "" : "s"} completed`
              : "Let’s get started")
          }
        />
      ) : (
        <p className="intake-form-progress muted">
          {completedCount} of {cards.length}{cards.at(-1)?.id === "submit" ? "" : "+"} steps done
        </p>
      )}
      {cards.map((card, index) => {
        const step = index + 1;
        if (card.id === "new_medication") return renderNewMedicationCard(card, step);
        if (card.id === "medications") return renderMedicationsCard(card, step);
        if (card.id === "strength_options_loading") return renderStrengthOptionsLoadingCard(card, step);
        if (card.id.startsWith("form:")) return renderMedFormCard(card, step);
        if (card.id.startsWith("strength:")) return renderMedStrengthCard(card, step);
        if (card.id === "age") return renderAgeCard(card, step);
        if (card.id === "sex") return renderSexCard(card, step);
        if (card.id === "reproductive") return renderReproductiveCard(card, step);
        if (card.id === "ob_care") return renderObCareCard(card, step);
        if (card.id === "allergies") return renderAllergiesCard(card, step);
        if (card.id === "followups_loading") {
          return renderLoadingCard(card, step, "Reviewing your answers");
        }
        if (card.id.startsWith("followup:")) return renderFollowUpCard(card, step);
        if (card.id === "labs_loading") return renderLoadingCard(card, step, "Checking labs");
        if (card.id === "labs") return renderLabsCard(card, step);
        if (card.id === "taps_loading") {
          return renderTapsLoadingCard(card, step);
        }
        if (card.id === tapsIntroCardId()) return renderTapsIntroCard(card, step);
        if (card.id === "taps_confirm") return renderTapsConfirmCard(card, step);
        if (card.id === tapsScreeningCardId() || tapsQuestionIdFromCard(card.id)) {
          return renderTapsScreeningCard(card, step);
        }
        if (card.id === "submit") return renderSubmitCard(card, step);
        return null;
      })}
      {cardError && <p className="intake-card-error" role="alert">{cardError}</p>}
      {parsing && (
        <p className="intake-loading" role="status">
          <span className="intake-loading-dot" aria-hidden="true" />
          Reading your message…
        </p>
      )}
    </div>
  );
});

export default ReviewIntakeFlow;
