/**
 * Adaptive patient intake helpers.
 *
 * Allergy reaction UX remains client-side. Lab panels and medication follow-ups
 * are driven by the backend adaptive trigger engine (`/api/intake/adaptive`)
 * using DailyMed label signals — not OpenRx-curated drug-class / med-pattern
 * tables. Allergy questionnaire chips come from `/api/intake/allergy-options`
 * (DailyMed labels for the full regimen only — never RxNorm MED-RT classes).
 * The "Other medication" path uses `/api/rxnorm/allergy-autocomplete`.
 */

function normalizeMedName(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s\-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Patient-facing label for a string or structured allergy record. */
export function allergyDisplayLabel(entry) {
  if (entry == null) return "";
  if (typeof entry === "string") return entry.trim();
  return String(
    entry.allergy
    || entry.reported_allergen
    || entry.normalized_name
    || ""
  ).trim();
}

/** Stable identity for selection / dedupe. */
export function allergyRecordKey(entry) {
  if (entry == null) return "";
  if (typeof entry === "string") return normalizeMedName(entry);
  if (entry.concept_id) return `concept:${normalizeMedName(entry.concept_id)}`;
  if (entry.rxcui) return `rxcui:${String(entry.rxcui)}`;
  if (entry.input_method === "patient_reported_text") {
    return `text:${normalizeMedName(entry.reported_allergen || entry.original_typed_text)}`;
  }
  return normalizeMedName(allergyDisplayLabel(entry));
}

/** Store chip selection as-is — no RxNorm normalize of label-derived text. */
export function buildLabelDerivedAllergyRecord(option) {
  const label = String(option?.label || "").trim();
  if (!label) return null;
  const conceptId = String(option?.id || normalizeMedName(label) || "").trim();
  return {
    allergy: label,
    source: "DailyMed",
    input_method: "label_derived_option",
    concept_id: conceptId || undefined,
  };
}

/** Other path: patient picked an RxNorm suggestion. */
export function buildRxNormAllergyRecord(suggestion, { typedText = "" } = {}) {
  const reported = String(
    suggestion?.reported_allergen
    || suggestion?.name
    || suggestion?.normalized_name
    || ""
  ).trim();
  if (!reported) return null;
  return {
    reported_allergen: reported,
    normalized_name: String(suggestion?.normalized_name || reported).trim() || null,
    rxcui: suggestion?.rxcui != null ? String(suggestion.rxcui) : null,
    input_method: "rxnorm_autocomplete",
    original_typed_text: String(typedText || "").trim() || undefined,
    term_type: suggestion?.term_type || undefined,
  };
}

/** Other path: explicit can't-find-it confirmation (never auto-accept typed text). */
export function buildPatientReportedAllergyRecord(text) {
  const reported = String(text || "").trim();
  if (!reported) return null;
  return {
    reported_allergen: reported,
    input_method: "patient_reported_text",
    normalized_name: null,
    rxcui: null,
    original_typed_text: reported,
  };
}

export function allergyRecordsEqual(a, b) {
  return allergyRecordKey(a) === allergyRecordKey(b);
}

export function mergeAllergyRecords(existing, next) {
  const out = [];
  const seen = new Set();
  for (const entry of [...(existing || []), ...(next || [])]) {
    const key = allergyRecordKey(entry);
    if (!key || seen.has(key)) continue;
    const label = allergyDisplayLabel(entry).toLowerCase();
    if (label === "no known medication allergies" || label === "no known drug allergies") {
      continue;
    }
    seen.add(key);
    out.push(entry);
  }
  return out;
}

export const ALLERGY_PROMPT =
  "Have you ever had an allergic or serious adverse reaction to any of the "
  + "following?\n\n"
  + "Select all that apply.";

export const LAB_PROMPT =
  "Some medications can be reviewed more accurately if recent laboratory results are available.\n\n"
  + "If you know any of these values, enter them now. Otherwise, choose Continue Without Labs.";

/** Fallback why-copy when the engine omits per-lab monitoring reasons. */
export const LAB_WHY = {
  creatinine: "Label recommends monitoring renal function / dose adjustment.",
  egfr: "Enter eGFR from your lab report if you have it (or creatinine).",
  weight_kg: "Needed to estimate creatinine clearance (CrCl) from your creatinine.",
  potassium: "Label recommends monitoring electrolytes with this medicine.",
  hba1c: "Helps review how well diabetes medicines are working.",
  ast: "Label recommends monitoring liver function.",
  alt: "Label recommends monitoring liver function.",
  bilirubin: "Label recommends monitoring liver function.",
  albumin: "Label recommends monitoring liver function.",
  ldl: "Helps review cholesterol treatment goals.",
  hdl: "Helps review cholesterol treatment goals.",
  triglycerides: "Helps review cholesterol treatment goals.",
  inr: "Label recommends monitoring anticoagulation (INR).",
  wbc: "Label recommends monitoring blood counts.",
  hemoglobin: "Label recommends monitoring blood counts.",
  platelets: "Label recommends monitoring blood counts.",
};

export const CONFIRM_PROMPT =
  "Before we continue, let's make sure I understood everything correctly.";

export const REVIEW_STEPS = [
  "Checking medication interactions",
  "Reviewing dosing recommendations",
  "Evaluating kidney and liver function",
  "Checking for contraindications",
  "Reviewing allergy risks",
  "Looking for duplicate therapies",
  "Reviewing monitoring recommendations",
  "Identifying opportunities to optimize therapy",
];

export const MED_FOLLOWUP_INTRO =
  "I found a few situations where a little more information will help make your medication review more accurate.";

/** Storage key for patient-scoped follow-up answers (OB care, etc.). */
export const PATIENT_FOLLOWUP_KEY = "patient";

/** Start-date chip: prescribed but not yet taken. */
export const START_NOT_STARTED = "I have not started taking it yet";
export const START_STATUS_NOT_STARTED = "not_started";
export const PICK_EXACT_DATE = "Pick an exact date";

/** True when med_follow_ups mark this med as not yet started. */
export function isNotStartedAnswer(medAnswers) {
  if (!medAnswers || typeof medAnswers !== "object") return false;
  return (
    medAnswers.start_status === START_STATUS_NOT_STARTED
    || medAnswers.start_date === START_NOT_STARTED
    || medAnswers.currently_taking === START_NOT_STARTED
  );
}

/**
 * Never ask info already ruled out by a prior answer.
 * last_dose when not started or currently_taking === "No";
 * start_date when not-started was already chosen on currently_taking.
 */
export function shouldSkipFollowUpQuestion(questionId, medAnswers) {
  if (!medAnswers || typeof medAnswers !== "object") return false;
  if (questionId === "start_date" && isNotStartedAnswer(medAnswers)) return true;
  if (questionId !== "last_dose") return false;
  if (isNotStartedAnswer(medAnswers)) return true;
  return medAnswers.currently_taking === "No";
}

/** Index of the next askable question, or -1 if none remain. */
export function nextAskableFollowUpIndex(questions, startIndex, medAnswers) {
  const list = questions || [];
  for (let i = Math.max(0, startIndex); i < list.length; i += 1) {
    if (!shouldSkipFollowUpQuestion(list[i]?.id, medAnswers)) return i;
  }
  return -1;
}

/**
 * Fields to merge into med_follow_ups for a follow-up answer.
 * Not-started also stores start_status (+ mirrored fields) for skip / review.
 */
export function enrichFollowUpAnswer(questionId, value) {
  if (questionId === "start_date" && value === START_NOT_STARTED) {
    return {
      start_date: value,
      start_status: START_STATUS_NOT_STARTED,
      currently_taking: "No",
    };
  }
  if (questionId === "currently_taking" && value === START_NOT_STARTED) {
    return {
      currently_taking: value,
      start_status: START_STATUS_NOT_STARTED,
      start_date: START_NOT_STARTED,
    };
  }
  return { [questionId]: value };
}

/** Chat / chip header for a follow-up block (patient-level vs medication). */
export function followUpBlockLabel(item) {
  if (!item) return "";
  if (item.scope === "patient" || !item.medication) {
    return item.label || "Your care";
  }
  return String(item.display_medication || item.medication);
}

/**
 * Message text for a follow-up question.
 * Includes section headers (Allergy History / Current Exposure / Care
 * Coordination) when the ui_section changes. Does not prefix the medication
 * display name — prompts already name the med where needed.
 */
export function followUpQuestionMessage(item, question, { previousQuestion } = {}) {
  if (!question?.prompt) return "";
  const parts = [];
  const section = String(question.ui_section || "").trim();
  const prevSection = String(previousQuestion?.ui_section || "").trim();
  if (section && section !== prevSection) {
    parts.push(section);
  }
  parts.push(question.prompt);
  return parts.join("\n\n");
}

const CORE_REACTION_OPTIONS = [
  "Hives",
  "Rash",
  "Itching",
  "Swelling of the face, lips, tongue, or throat",
  "Trouble breathing or wheezing",
  "Anaphylaxis",
  "Nausea or vomiting",
  "Diarrhea",
];

const FLUOROQUINOLONE_REACTION_OPTIONS = ["Tendon pain or rupture"];

export const ALLERGY_REACTION_TIMING_OPTIONS = [
  "Within 1 hour",
  "1–24 hours",
  "More than 24 hours",
  "I don't remember",
];

export const ALLERGY_EMERGENCY_OPTIONS = [
  "I used an EpiPen®",
  "I went to the emergency department",
  "I was admitted to the hospital",
  "I called 911 or arrived by ambulance",
  "No emergency treatment",
];

export const ALLERGY_WHEN_OPTIONS = [
  "Within the past year",
  "1–5 years ago",
  "More than 5 years ago",
  "During childhood",
  "I don't remember",
];

export const ALLERGY_RECHALLENGE_OPTIONS = [
  "Yes, without problems",
  "Yes, and the reaction happened again",
  "No",
  "I'm not sure",
];

/** Adaptive reaction choices based on selected allergy labels. */
export function recommendAllergyReactionOptions(allergies) {
  const labels = (allergies || []).map((item) => allergyDisplayLabel(item).toLowerCase());
  const options = [...CORE_REACTION_OPTIONS];
  if (labels.some((label) => (
    label.includes("fluoroquinolone")
    || label.includes("ciprofloxacin")
    || label.includes("levofloxacin")
  ))) {
    options.push(...FLUOROQUINOLONE_REACTION_OPTIONS);
  }
  options.push("Other");
  return options;
}

export function allergyReactionPrompt(options) {
  return (
    "What reaction did you have? (Select all that apply.)\n\n"
    + `(${options.join(" / ")})`
  );
}

export function allergyEmergencyPrompt() {
  return (
    "Did you receive emergency treatment because of this reaction? (Select all that apply.)\n\n"
    + `(${ALLERGY_EMERGENCY_OPTIONS.join(" / ")})`
  );
}

export function allergyTimingPrompt() {
  return (
    "About how long after taking the medication did the reaction occur?\n\n"
    + `(${ALLERGY_REACTION_TIMING_OPTIONS.join(" / ")})`
  );
}

export function allergyWhenPrompt() {
  return (
    "About when did this reaction occur?\n\n"
    + `(${ALLERGY_WHEN_OPTIONS.join(" / ")})`
  );
}

export function allergyRechallengePrompt() {
  return (
    "Have you taken this medication or a similar medication since then?\n\n"
    + `(${ALLERGY_RECHALLENGE_OPTIONS.join(" / ")})`
  );
}

/**
 * Common self-report allergy chips always offered (not inferred from regimen labels).
 */
export const COMMON_ALLERGY_OPTIONS = [
  {
    id: "penicillin",
    label: "Penicillin or related antibiotics",
    kind: "class",
    source: "common",
  },
  {
    id: "sulfa",
    label: "Sulfa antibiotics",
    kind: "class",
    source: "common",
  },
  {
    id: "salicylate",
    label: "Aspirin or salicylates",
    kind: "class",
    source: "common",
  },
  {
    id: "nsaid",
    label: "NSAIDs",
    kind: "class",
    source: "common",
  },
];

/**
 * Fallback allergy chips when the allergy-options API is unavailable.
 */
export function recommendAllergyOptions(medications = [], _options = {}) {
  const meds = (medications || []).map((name) => String(name || "").trim()).filter(Boolean);
  const options = COMMON_ALLERGY_OPTIONS.map((option) => ({
    ...option,
    medications: [],
  }));
  if (meds.length) {
    options.push({
      id: "current_list",
      label: "Any medication in your current list",
      kind: "medication",
      medications: meds,
    });
  }
  options.push({ id: "other", label: "Another medication", kind: "other" });
  options.push({ id: "nkda", label: "No known drug allergies", kind: "nkda" });
  return options;
}

/**
 * Ensure common self-report chips are present even if an API response omitted them.
 */
export function ensureCommonAllergyOptions(options, medications = []) {
  const fallback = recommendAllergyOptions(medications);
  const existing = normalizeAllergyOptions(options);
  if (!existing.length) return fallback;

  const byId = new Map(existing.map((option) => [option.id, option]));
  const merged = [];
  for (const common of COMMON_ALLERGY_OPTIONS) {
    merged.push(byId.get(common.id) || { ...common, medications: [] });
    byId.delete(common.id);
  }
  for (const option of existing) {
    if (!byId.has(option.id)) continue;
    merged.push(option);
    byId.delete(option.id);
  }
  if (![...merged].some((option) => option.id === "other")) {
    merged.push({ id: "other", label: "Another medication", kind: "other" });
  }
  if (![...merged].some((option) => option.id === "nkda")) {
    merged.push({ id: "nkda", label: "No known drug allergies", kind: "nkda" });
  }
  return merged;
}

/**
 * Normalize API / fallback allergy option objects for UI chips.
 */
export function normalizeAllergyOptions(options) {
  return (options || [])
    .map((option) => {
      if (!option || typeof option !== "object") return null;
      const id = String(option.id || "").trim();
      const label = String(option.label || "").trim();
      const kind = String(option.kind || "").trim() || "class";
      if (!id || !label) return null;
      return {
        id,
        label,
        kind,
        source: option.source || null,
        medications: Array.isArray(option.medications) ? option.medications : [],
      };
    })
    .filter(Boolean);
}

export function labWhyForKey(key) {
  return LAB_WHY[key] || "Helps review this medication more accurately.";
}

/**
 * Labs come from the DailyMed adaptive engine only.
 * Kept as an empty stub so callers degrade gracefully when the engine is offline.
 */
export function recommendLabPanels(_medications) {
  return [];
}

export function flattenLabFields(panels) {
  const seen = new Set();
  const fields = [];
  for (const panel of panels || []) {
    for (const lab of panel.labs || []) {
      if (!lab?.key || lab.key === "crcl" || seen.has(lab.key)) continue;
      seen.add(lab.key);
      fields.push({
        ...lab,
        panel: panel.title,
        why: lab.why || labWhyForKey(lab.key),
      });
    }
  }
  return fields;
}

export function formatAllergyLabelWithSeverity(allergy, allergyDetails) {
  const base = allergyDisplayLabel(allergy);
  if (!base) return base;
  const reactions = (allergyDetails?.reactions || []).map((r) => String(r).toLowerCase());
  const severe = reactions.some((r) => (
    r.includes("anaphylaxis")
    || r.includes("trouble breathing")
    || r.includes("wheezing")
    || r.includes("swelling of the face")
  ));
  if (severe && !/\banaphylaxis\b/i.test(base)) {
    return `${base} (anaphylaxis)`;
  }
  return base;
}

/** Build allergy detail shape from a med follow-up answer bag. */
export function allergyDetailsFromFollowUpAnswers(answers) {
  if (!answers || typeof answers !== "object") return null;
  const reactions = Array.isArray(answers.allergy_reaction) ? answers.allergy_reaction : [];
  if (
    !reactions.length
    && !answers.allergy_timing
    && !answers.allergy_when
    && !answers.allergy_rechallenge
    && !answers.allergy_reaction_other
  ) {
    return null;
  }
  return {
    reactions,
    otherDescription: answers.allergy_reaction_other || undefined,
    timing: answers.allergy_timing || undefined,
    emergency: Array.isArray(answers.allergy_emergency) ? answers.allergy_emergency : undefined,
    when: answers.allergy_when || undefined,
    rechallenge: answers.allergy_rechallenge || undefined,
  };
}

function detailsForAllergyAnnotation(allergy, allergyDetails, options = {}) {
  const byMed = options.allergyDetailsByMed || {};
  const followUps = options.medFollowUps || {};
  const label = normalizeMedName(allergyDisplayLabel(allergy));
  const conceptId = normalizeMedName(
    (typeof allergy === "object" && allergy?.concept_id) || ""
  );

  const bagsByMed = {};
  for (const [med, details] of Object.entries(byMed)) {
    if (details) bagsByMed[med] = details;
  }
  for (const [med, answers] of Object.entries(followUps)) {
    if (bagsByMed[med]) continue;
    const fromAnswers = allergyDetailsFromFollowUpAnswers(answers);
    if (fromAnswers) bagsByMed[med] = fromAnswers;
  }

  const medEntries = Object.entries(bagsByMed);
  if (!medEntries.length) return allergyDetails;

  const matchMed = (predicate) => {
    const hit = medEntries.find(([med]) => predicate(normalizeMedName(med)));
    return hit ? hit[1] : null;
  };

  if (
    conceptId === "penicillin"
    || conceptId.includes("penicillin")
    || label.includes("penicillin")
  ) {
    const hit = matchMed((med) => /penicillin|amoxicillin|ampicillin|augmentin/.test(med));
    if (hit) return hit;
  }
  if (conceptId === "sulfa" || label.includes("sulfa")) {
    const hit = matchMed((med) => /sulfa|sulfamethoxazole|trimethoprim|bactrim|septra/.test(med));
    if (hit) return hit;
  }
  if (conceptId.includes("ace") || label.includes("ace inhibitor")) {
    const hit = matchMed((med) => /pril\b|lisinopril|enalapril|ramipril/.test(med));
    if (hit) return hit;
  }

  if (label) {
    const hit = matchMed((med) => med.includes(label) || label.includes(med));
    if (hit) return hit;
  }

  if (medEntries.length === 1) return medEntries[0][1];
  return allergyDetails;
}

/**
 * Annotate structured allergy records (or plain strings) before analysis.
 * Chip concepts stay label-derived; only the display field gains severity.
 * Prefer per-medication deep-dive details when available so multi-allergy
 * interviews do not overwrite one shared reaction blob.
 */
export function annotateAllergiesForAnalysis(allergies, allergyDetails, options = {}) {
  return (allergies || []).map((entry) => {
    if (entry == null) return entry;
    const details = detailsForAllergyAnnotation(entry, allergyDetails, options);
    if (typeof entry === "string") {
      return formatAllergyLabelWithSeverity(entry, details);
    }
    const labeled = formatAllergyLabelWithSeverity(entry, details);
    if (entry.allergy) {
      return { ...entry, allergy: labeled };
    }
    if (entry.reported_allergen) {
      return { ...entry, reported_allergen: entry.reported_allergen, allergy: labeled };
    }
    return { ...entry, allergy: labeled };
  });
}

function medicationNamesForAdaptive(medications = []) {
  return (medications || [])
    .map((item) => {
      if (typeof item === "string") return item.trim();
      if (item && typeof item === "object") {
        return String(item.name || item.medication || item.generic_name || "").trim();
      }
      return "";
    })
    .filter(Boolean);
}

function numericLabsForAdaptive(labs = {}) {
  const next = {};
  for (const [key, value] of Object.entries(labsWithoutWeight(labs))) {
    if (value == null || value === "") continue;
    const numeric = typeof value === "number" ? value : Number(value);
    if (Number.isFinite(numeric)) next[key] = numeric;
  }
  return next;
}

/** Build API payload for the adaptive trigger engine. */
export function adaptiveIntakePayload(profile, { answeredQuestionIds = [] } = {}) {
  const weightKg = profileWeightKg(profile);
  return {
    medications: medicationNamesForAdaptive(profile?.medications),
    age: profile?.age ?? null,
    sex: profile?.sex ?? null,
    pregnant: profile?.pregnant ?? null,
    breastfeeding: profile?.breastfeeding ?? null,
    menopausal: profile?.menopausal ?? null,
    allergies: profile?.allergies || [],
    labs: numericLabsForAdaptive(profile?.labs || {}),
    weight_kg: weightKg,
    conditions: profile?.conditions || [],
    answered_question_ids: answeredQuestionIds,
    med_follow_ups: profile?.medFollowUps || {},
  };
}

/** Weight may live on vitals, top-level weight_kg, or a lab draft key. */
export function profileWeightKg(profile) {
  const vitals = profile?.vitals || {};
  for (const value of [vitals.weight_kg, profile?.weight_kg, profile?.labs?.weight_kg]) {
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return null;
}

export function labsWithoutWeight(labs = {}) {
  const next = { ...(labs || {}) };
  delete next.weight_kg;
  return next;
}

/**
 * Split lab draft / saved labs into true labs vs weight vital.
 * Weight is collected on the kidney panel after creatinine but stored as vitals.
 */
export function applyLabDraftToProfile(profile, labDraft = {}) {
  const labs = { ...(profile?.labs || {}) };
  let weightKg = profileWeightKg(profile);
  for (const [key, raw] of Object.entries(labDraft || {})) {
    const trimmed = String(raw ?? "").trim();
    if (!trimmed) {
      if (key === "weight_kg") continue;
      delete labs[key];
      continue;
    }
    const value = Number(trimmed);
    if (!Number.isFinite(value)) continue;
    if (key === "weight_kg") {
      weightKg = value;
      continue;
    }
    labs[key] = value;
  }
  delete labs.weight_kg;
  const next = {
    ...profile,
    labs,
  };
  if (weightKg != null) {
    next.weight_kg = weightKg;
    next.vitals = { ...(profile?.vitals || {}), weight_kg: weightKg };
  }
  return next;
}

/** True when kidney panels still need weight after creatinine was entered. */
export function labPanelsNeedWeight(panels, profile) {
  if (profileWeightKg(profile) != null) return false;
  const creatinine = profile?.labs?.creatinine;
  if (creatinine == null || creatinine === "") return false;
  return flattenLabFields(panels).some((field) => field.key === "weight_kg");
}

export function reproductiveLabel(profile) {
  if (!profile || profile.sex !== "female") return null;
  if (profile.pregnant && profile.breastfeeding) return "Pregnant and breastfeeding";
  if (profile.pregnant) return "Pregnant";
  if (profile.breastfeeding) return "Breastfeeding";
  if (profile.menopausal) return "Postmenopausal";
  if ("pregnant" in profile || "menopausal" in profile) return "None of the above";
  return null;
}
