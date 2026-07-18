/**
 * Adaptive patient intake helpers.
 *
 * Allergy reaction UX remains client-side. Lab panels and medication follow-ups
 * are driven by the backend adaptive trigger engine (`/api/intake/adaptive`)
 * using DailyMed label signals — not OpenRx-curated drug-class / med-pattern
 * tables. Early allergy prompts use RxNorm class names when resolved, else the
 * entered medication name.
 */

function normalizeMedName(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s\-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export const ALLERGY_PROMPT =
  "Do you have any medication allergies?\n\n"
  + "Choose No known medication allergies, or add another allergy.";

export const LAB_PROMPT =
  "Some medications can be reviewed more accurately if recent laboratory results are available.\n\n"
  + "If you know any of these values, enter them now. Otherwise, choose Continue Without Labs.";

/** Short trust-building reasons shown beside requested labs. */
export const LAB_WHY = {
  creatinine: "Helps determine whether medication doses should be adjusted.",
  potassium: "Helps check whether electrolytes are in a safe range with these medicines.",
  hba1c: "Helps review how well diabetes medicines are working.",
  ast: "Helps check whether liver monitoring is needed for these medicines.",
  alt: "Helps check whether liver monitoring is needed for these medicines.",
  ldl: "Helps review cholesterol treatment goals.",
  hdl: "Helps review cholesterol treatment goals.",
  triglycerides: "Helps review cholesterol treatment goals.",
  inr: "Helps check whether blood-thinner dosing is in a safe range.",
  wbc: "Helps check blood counts when a medicine can affect the bone marrow.",
  hemoglobin: "Helps check blood counts when a medicine can affect the bone marrow.",
  platelets: "Helps check blood counts when a medicine can affect the bone marrow.",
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
  const labels = (allergies || []).map((item) => String(item).toLowerCase());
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
 * Early allergy checks for entered medications — no OpenRx-curated class catalog.
 *
 * Prefer RxNorm pharmacologic class labels from `resolvedByMed` when provided;
 * otherwise ask about the medication name itself.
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
      // Aliases for existing intake callers.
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
 * Generic allergy chips — NKDA / Other only.
 * Do not invent OpenRx-curated allergen classes from medication pattern tables.
 */
export function recommendAllergyOptions(_medications, _options = {}) {
  return [
    { id: "nkda", label: "No known medication allergies", kind: "nkda" },
    { id: "other", label: "Other medication allergy", kind: "other" },
  ];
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
  const base = String(allergy || "").trim();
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
