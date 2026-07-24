/**
 * Short grounded side-effect Q&A for the patient "I'm experiencing a side effect" intent.
 *
 * Collects medication → symptom → timing, builds a label-grounded question, and
 * reuses streamMedicationQuestion (questionId: experiencing_side_effect).
 * Does not diagnose or claim causality.
 */

export const SIDE_EFFECT_QUESTION_ID = "experiencing_side_effect";

export const SIDE_EFFECT_MEDICATION_FOLLOW_UP =
  "Which medicine are you asking about?\n\n"
  + "Type to search and pick from suggestions, or upload a photo or PDF of your prescription.";

export const SIDE_EFFECT_SYMPTOM_PROMPT =
  "What are you noticing? Pick the closest match, or choose Something else…";

export const SIDE_EFFECT_TIMING_PROMPT = "When did this start?";

export const SIDE_EFFECT_AFTER_PROMPT =
  "Would you like to ask about another side effect, or review all of your medications?";

/** Gather steps while streaming a side-effect answer. */
export const SIDE_EFFECT_GATHER_STEPS = new Set([
  "se_answering",
]);

/** Chip-only steps (composer locked). */
export const SIDE_EFFECT_CHIP_STEPS = new Set([
  "se_answering",
]);

export const SIDE_EFFECT_SYMPTOM_OPTIONS = [
  { id: "nausea", label: "Nausea or upset stomach" },
  { id: "dizziness", label: "Dizziness or lightheaded" },
  { id: "rash", label: "Rash or itching" },
  { id: "headache", label: "Headache" },
  { id: "fatigue", label: "Tiredness or fatigue" },
  { id: "sleep", label: "Trouble sleeping" },
  { id: "mood", label: "Mood changes" },
  { id: "other", label: "Something else…", freeText: true },
];

const OTHER_SYMPTOM_OPTION = SIDE_EFFECT_SYMPTOM_OPTIONS.find((item) => item.id === "other")
  || { id: "other", label: "Something else…", freeText: true };

/**
 * Prefer MedlinePlus symptom bullets when available; always keep Something else….
 * @param {Array<{ id?: string, label: string, serious?: boolean }>} fetched
 */
export function mergeSideEffectSymptomOptions(
  fetched = [],
  { medlineOnly = false, defaults = SIDE_EFFECT_SYMPTOM_OPTIONS } = {},
) {
  const fallbackOther = defaults.find((item) => item.id === "other") || OTHER_SYMPTOM_OPTION;
  const merged = [];
  const seen = new Set();
  for (const option of fetched || []) {
    const label = String(option?.label || "").trim();
    if (!label) continue;
    const id = String(option?.id || label.toLowerCase().replace(/[^a-z0-9]+/g, "_")).trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    merged.push({
      id,
      label,
      ...(option?.serious ? { serious: true } : {}),
    });
  }
  if (!merged.length) return medlineOnly ? [fallbackOther] : defaults;
  merged.push(fallbackOther);
  return merged.slice(0, 12);
}

export const SIDE_EFFECT_TIMING_OPTIONS = [
  { id: "today", label: "Today" },
  { id: "this_week", label: "This week" },
  { id: "longer", label: "Longer than a week" },
  { id: "not_sure", label: "Not sure" },
];

export const SIDE_EFFECT_AFTER_OPTIONS = [
  { id: "another", label: "Ask about another side effect" },
  { id: "review_all", label: "Review all of my medications" },
];

/**
 * Human-readable symptom phrase for the grounded question.
 * @param {{ id?: string, label?: string } | string | null} symptom
 * @param {string} [otherText]
 */
export function sideEffectSymptomPhrase(symptom, otherText = "") {
  if (typeof symptom === "string") {
    const trimmed = symptom.trim();
    return trimmed || "a symptom";
  }
  if (symptom?.id === "other" || symptom?.freeText) {
    const other = String(otherText || "").trim();
    return other || "a symptom";
  }
  const label = String(symptom?.label || "").trim();
  if (!label) return "a symptom";
  // Lowercase chip labels for natural question prose (keep user free-text as typed).
  return label.charAt(0).toLowerCase() + label.slice(1);
}

/**
 * Timing phrase for the grounded question.
 * @param {{ id?: string, label?: string } | string | null} timing
 */
export function sideEffectTimingPhrase(timing) {
  const id = typeof timing === "string" ? timing : timing?.id;
  switch (id) {
    case "today":
      return "today";
    case "this_week":
      return "this week";
    case "longer":
      return "more than a week ago";
    case "not_sure":
      return "I'm not sure when it started";
    default: {
      const label = typeof timing === "string"
        ? timing
        : String(timing?.label || "").trim();
      return label ? label.toLowerCase() : "recently";
    }
  }
}

/**
 * Build a grounded experiential question for DailyMed adverse/warnings sections.
 * Avoids diagnostic / causality wording — asks what the label says.
 *
 * @param {{
 *   medication: string,
 *   symptom: { id?: string, label?: string } | string,
 *   timing: { id?: string, label?: string } | string,
 *   otherText?: string,
 * }} args
 */
export function buildSideEffectQuestion({
  medication,
  symptom,
  timing,
  otherText = "",
} = {}) {
  const med = String(medication || "this medication").trim() || "this medication";
  const symptomPhrase = sideEffectSymptomPhrase(symptom, otherText);
  const timingPhrase = sideEffectTimingPhrase(timing);

  return (
    `I'm experiencing ${symptomPhrase} while taking ${med}. `
    + `It started ${timingPhrase}. `
    + `According to MedlinePlus and the medication label, is this a known side effect or warning, `
    + `and when should I contact a pharmacist or doctor?`
  );
}

/**
 * Ordered phases for the short side-effect path (progress UI).
 */
export function buildSideEffectIntakePhases() {
  return [
    { id: "medication", label: "Medication" },
    { id: "symptom", label: "What you're noticing" },
    { id: "timing", label: "When it started" },
    { id: "answer", label: "Answer" },
  ];
}

/**
 * Map gatherStep → phase id for side-effect progress.
 * @param {string|null} gatherStep
 */
export function sideEffectPhaseIdForGatherStep(gatherStep) {
  if (gatherStep === "se_answering") return "answer";
  return null;
}
