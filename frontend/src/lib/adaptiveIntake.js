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
  "Before we review your medications, have you ever had an allergic or serious "
  + "adverse reaction to any of the following?\n\n"
  + "Select all that apply.";

export const LAB_PROMPT =
  "Some medications can be reviewed more accurately if recent laboratory results are available.\n\n"
  + "If you know any of these values, enter them now. Otherwise, choose Continue Without Labs.";

/** Fallback why-copy when the engine omits per-lab monitoring reasons. */
export const LAB_WHY = {
  creatinine: "Label recommends monitoring renal function / dose adjustment.",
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
  "Based on your answers and medication labeling, I need a few more details before we finish.";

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
    "About how old were you when this reaction occurred?\n\n"
    + `(${ALLERGY_WHEN_OPTIONS.join(" / ")})`
  );
}

export function allergyRechallengePrompt() {
  return (
    "Have you taken this medication or a similar medication since then?\n\n"
    + `(${ALLERGY_RECHALLENGE_OPTIONS.join(" / ")})`
  );
}

/** Stable id for an allergy label (RxNorm class or medication name). */
export function allergenIdFromLabel(label) {
  const normalized = normalizeMedName(label);
  return normalized || null;
}

/**
 * @deprecated Per-medication interrupt prompts were removed. Prefer API options.
 * Kept for tests that assert label resolution helpers.
 */
export function buildEarlyAllergyChecks(medications, { resolvedByMed = {} } = {}) {
  const meds = medications || [];
  const seen = new Set();
  const hits = [];
  for (const med of meds) {
    const name = String(med || "").trim();
    if (!name) continue;
    const key = normalizeMedName(name);
    const resolved = resolvedByMed[key] || resolvedByMed[name] || null;
    const allergenLabel = String(
      resolved?.allergenLabel || resolved?.classLabel || name
    ).trim() || name;
    const allergenId = String(
      resolved?.allergenId || resolved?.classId || allergenIdFromLabel(allergenLabel) || key
    );
    if (seen.has(allergenId)) continue;
    seen.add(allergenId);
    hits.push({
      medication: name,
      allergenId,
      allergenLabel,
      classId: allergenId,
      classLabel: allergenLabel,
    });
  }
  return hits;
}

/** @deprecated Use buildEarlyAllergyChecks. */
export function detectAllergenClassMedications(medications, options) {
  return buildEarlyAllergyChecks(medications, options);
}

/**
 * @deprecated Per-medication Yes/No prompts removed from PatientHome.
 */
export function earlyAllergyPrompt({ medication, allergenLabel, classLabel }) {
  const med = String(medication || "this medication").trim();
  const label = String(allergenLabel || classLabel || med).trim() || med;
  const sameAsMed = normalizeMedName(label) === normalizeMedName(med);
  const askAbout = sameAsMed ? `${label} (or related medicines)` : label;
  return `You entered ${med}. Before we continue, are you allergic to ${askAbout}?`;
}

/** @deprecated Use earlyAllergyPrompt. */
export function allergenClassPrompt(hit) {
  return earlyAllergyPrompt(hit);
}

/** @deprecated Use allergenIdFromLabel. */
export function allergyClassIdFromLabel(label) {
  return allergenIdFromLabel(label);
}

/**
 * Fallback allergy chips when the allergy-options API is unavailable.
 * Do not invent OpenRx-curated allergen classes from medication pattern tables.
 */
export function recommendAllergyOptions(_medications, _options = {}) {
  return [
    {
      id: "current_list",
      label: "Any medication in your current list",
      kind: "medication",
    },
    { id: "other", label: "Another medication", kind: "other" },
    { id: "nkda", label: "No known drug allergies", kind: "nkda" },
  ];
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
      if (!lab?.key || lab.key === "egfr" || seen.has(lab.key)) continue;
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

/**
 * Annotate structured allergy records (or plain strings) before analysis.
 * Chip concepts stay label-derived; only the display field gains severity.
 */
export function annotateAllergiesForAnalysis(allergies, allergyDetails) {
  return (allergies || []).map((entry) => {
    if (entry == null) return entry;
    if (typeof entry === "string") {
      return formatAllergyLabelWithSeverity(entry, allergyDetails);
    }
    const labeled = formatAllergyLabelWithSeverity(entry, allergyDetails);
    if (entry.allergy) {
      return { ...entry, allergy: labeled };
    }
    if (entry.reported_allergen) {
      return { ...entry, reported_allergen: entry.reported_allergen, allergy: labeled };
    }
    return { ...entry, allergy: labeled };
  });
}

/** Build API payload for the adaptive trigger engine. */
export function adaptiveIntakePayload(profile, { answeredQuestionIds = [] } = {}) {
  return {
    medications: profile?.medications || [],
    age: profile?.age ?? null,
    sex: profile?.sex ?? null,
    pregnant: profile?.pregnant ?? null,
    breastfeeding: profile?.breastfeeding ?? null,
    menopausal: profile?.menopausal ?? null,
    allergies: profile?.allergies || [],
    labs: profile?.labs || {},
    conditions: profile?.conditions || [],
    answered_question_ids: answeredQuestionIds,
    med_follow_ups: profile?.medFollowUps || {},
  };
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
