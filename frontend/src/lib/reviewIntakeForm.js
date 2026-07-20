/**
 * Progressive intake form for the "Review all of my medications" flow.
 *
 * Instead of a long chat Q&A, the patient fills a dynamic form that grows one
 * card at a time as the backend needs more data:
 *
 *   medications → age → sex → reproductive (female) → OB care (pregnant /
 *   breastfeeding) → allergies → adaptive per-med follow-ups → labs → submit
 *
 * This module holds the pure state logic (card visibility, answer application,
 * free-text merge, profile building); `ReviewIntakeFlow.jsx` renders it.
 */

import {
  PATIENT_FOLLOWUP_KEY,
  enrichFollowUpAnswer,
  nextAskableFollowUpIndex,
} from "./adaptiveIntake.js";

export const REVIEW_MIN_AGE = 1;
export const REVIEW_MAX_AGE = 120;

export const REVIEW_SEX_OPTIONS = [
  { id: "female", label: "Female", sex: "female" },
  { id: "male", label: "Male", sex: "male" },
];

export const REVIEW_REPRODUCTIVE_OPTIONS = [
  { id: "pregnant", label: "Pregnant", pregnant: true, breastfeeding: false, menopausal: false },
  { id: "breastfeeding", label: "Breastfeeding", pregnant: false, breastfeeding: true, menopausal: false },
  { id: "postmenopausal", label: "Postmenopausal", pregnant: false, breastfeeding: false, menopausal: true },
  { id: "none", label: "None of the above", pregnant: false, breastfeeding: false, menopausal: false },
];

export const REVIEW_OB_CARE_OPTIONS = [
  { id: "yes", label: "Yes" },
  { id: "no", label: "No" },
  { id: "not_sure", label: "Not sure" },
];

/** Follow-up ids whose answers mirror into allergy detail blobs for analysis. */
export const ALLERGY_DETAIL_FOLLOWUP_IDS = new Set([
  "allergy_reaction",
  "allergy_timing",
  "allergy_emergency",
  "allergy_when",
  "allergy_rechallenge",
  "allergy_reaction_other",
]);

export function parseReviewAge(value) {
  const digits = String(value ?? "").replace(/\D/g, "").slice(0, 3);
  if (!digits) return null;
  const age = Number(digits);
  if (!Number.isInteger(age) || age < REVIEW_MIN_AGE || age > REVIEW_MAX_AGE) return null;
  return age;
}

export function emptyReviewForm(initialMedications = [], { newMedication = null } = {}) {
  const newMed = String(newMedication || "").trim() || null;
  const others = (initialMedications || [])
    .map((name) => String(name || "").trim())
    .filter(Boolean)
    .filter((name) => !newMed || !sameName(name, newMed));
  return {
    newMedication: newMed,
    newMedConfirmed: Boolean(newMed),
    medications: others,
    medsConfirmed: false,
    age: null,
    sex: null,
    pregnant: null,
    breastfeeding: null,
    menopausal: null,
    reproductiveDone: false,
    obCare: null,
    allergies: [],
    allergiesReviewed: false,
    allergyDetails: undefined,
    allergyDetailsByMed: undefined,
    medFollowUps: {},
    labs: {},
    labsDone: false,
  };
}

function sameName(a, b) {
  return String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
}

export function addMedicationToForm(form, name) {
  const canonical = String(name || "").trim();
  if (!canonical) return form;
  if (form.medications.some((item) => sameName(item, canonical))) return form;
  return { ...form, medications: [...form.medications, canonical] };
}

export function removeMedicationFromForm(form, name) {
  return {
    ...form,
    medications: form.medications.filter((item) => !sameName(item, name)),
  };
}

/** Stable id for a follow-up block card. */
export function followUpCardKey(item) {
  return `followup:${item?.medication || PATIENT_FOLLOWUP_KEY}`;
}

export function followUpAnswerBagKey(item) {
  return item?.medication || PATIENT_FOLLOWUP_KEY;
}

/** First askable question in a block that has no answer yet, or null. */
export function nextFollowUpQuestion(item, medFollowUps) {
  const answers = (medFollowUps || {})[followUpAnswerBagKey(item)] || {};
  let idx = nextAskableFollowUpIndex(item?.questions, 0, answers);
  while (idx >= 0) {
    const question = item.questions[idx];
    if (answers[question.id] === undefined) return question;
    idx = nextAskableFollowUpIndex(item.questions, idx + 1, answers);
  }
  return null;
}

export function followUpBlockComplete(item, medFollowUps) {
  return nextFollowUpQuestion(item, medFollowUps) === null;
}

/** Askable questions with answers so a completed block can show its rows. */
export function answeredFollowUpRows(item, medFollowUps) {
  const answers = (medFollowUps || {})[followUpAnswerBagKey(item)] || {};
  const rows = [];
  let idx = nextAskableFollowUpIndex(item?.questions, 0, answers);
  while (idx >= 0) {
    const question = item.questions[idx];
    const value = answers[question.id];
    if (value !== undefined) {
      rows.push({
        question,
        value,
        display: Array.isArray(value) ? value.join(", ") : String(value),
      });
    }
    idx = nextAskableFollowUpIndex(item.questions, idx + 1, answers);
  }
  return rows;
}

/**
 * Ordered visible cards for the progressive form.
 * Cards appear one at a time: everything up to (and including) the first
 * incomplete card. `followUpQueue` / `labPanels` are `null` until fetched —
 * a loading placeholder card is emitted while the backend decides what to ask.
 *
 * `mode: "new_med"` inserts a single-pick new-medication card first; the other
 * medications list may then be confirmed empty.
 */
export function visibleReviewCards(
  form,
  { followUpQueue = null, labPanels = null, mode = "review_all" } = {}
) {
  const cards = [];
  const add = (id, complete, extra = {}) => {
    cards.push({ id, complete, ...extra });
    return complete;
  };
  const done = (list) => list.map((card, index) => ({
    ...card,
    status: card.complete
      ? "complete"
      : (index === list.length - 1 ? "active" : "pending"),
  }));

  if (mode === "new_med") {
    if (!add("new_medication", form.newMedConfirmed && Boolean(form.newMedication))) {
      return done(cards);
    }
    // Other medicines are optional once the new med is known.
    if (!add("medications", form.medsConfirmed)) return done(cards);
  } else if (!add("medications", form.medsConfirmed && form.medications.length > 0)) {
    return done(cards);
  }
  if (!add("age", form.age != null)) return done(cards);
  if (!add("sex", Boolean(form.sex))) return done(cards);
  if (form.sex === "female") {
    if (!add("reproductive", form.reproductiveDone)) return done(cards);
    if (form.pregnant || form.breastfeeding) {
      if (!add("ob_care", Boolean(form.obCare))) return done(cards);
    }
  }
  if (!add("allergies", form.allergiesReviewed)) return done(cards);

  if (followUpQueue === null) {
    add("followups_loading", false);
    return done(cards);
  }
  for (const item of followUpQueue) {
    if (!add(followUpCardKey(item), followUpBlockComplete(item, form.medFollowUps), { followUp: item })) {
      return done(cards);
    }
  }

  if (labPanels === null) {
    add("labs_loading", false);
    return done(cards);
  }
  if (labPanels.length > 0) {
    if (!add("labs", form.labsDone)) return done(cards);
  }

  add("submit", false);
  return done(cards);
}

export function reviewFormReadyToSubmit(
  form,
  { followUpQueue = null, labPanels = null, mode = "review_all" } = {}
) {
  const cards = visibleReviewCards(form, { followUpQueue, labPanels, mode });
  return cards[cards.length - 1]?.id === "submit";
}

/**
 * Apply one follow-up answer: enrich (start-date mirrors) and keep allergy
 * detail blobs in sync for the analysis payload (port of the chat flow's
 * syncAllergyDetailsFromAnswer).
 */
export function applyFollowUpAnswer(form, medKey, questionId, value) {
  const prior = form.medFollowUps || {};
  const medAnswers = {
    ...(prior[medKey] || {}),
    ...enrichFollowUpAnswer(questionId, value),
  };
  let next = { ...form, medFollowUps: { ...prior, [medKey]: medAnswers } };

  if (ALLERGY_DETAIL_FOLLOWUP_IDS.has(questionId)) {
    const medName = medKey === PATIENT_FOLLOWUP_KEY ? "" : String(medKey || "").trim();
    const priorByMed = form.allergyDetailsByMed || {};
    const base = medName
      ? { ...(priorByMed[medName] || {}) }
      : { ...(form.allergyDetails || {}) };
    const asList = (input) => (Array.isArray(input)
      ? input
      : String(input || "").split(",").map((s) => s.trim()).filter(Boolean));
    if (questionId === "allergy_reaction") base.reactions = asList(value);
    else if (questionId === "allergy_reaction_other") base.otherDescription = value;
    else if (questionId === "allergy_timing") base.timing = value;
    else if (questionId === "allergy_emergency") base.emergency = asList(value);
    else if (questionId === "allergy_when") base.when = value;
    else if (questionId === "allergy_rechallenge") base.rechallenge = value;
    next = medName
      ? {
        ...next,
        allergyDetails: base,
        allergyDetailsByMed: { ...priorByMed, [medName]: base },
      }
      : { ...next, allergyDetails: base };
  }
  return next;
}

/** Reopen a follow-up block: drop its answers so its questions re-ask. */
export function clearFollowUpBlockAnswers(form, item) {
  const medKey = followUpAnswerBagKey(item);
  const prior = form.medFollowUps || {};
  if (!prior[medKey]) return form;
  const nextFollowUps = { ...prior };
  delete nextFollowUps[medKey];
  return { ...form, medFollowUps: nextFollowUps };
}

/** ob_care mirrors into the patient-scoped follow-up bag for the engine. */
export function withReviewObCare(form, label) {
  const prior = form.medFollowUps || {};
  return {
    ...form,
    obCare: label,
    medFollowUps: {
      ...prior,
      [PATIENT_FOLLOWUP_KEY]: {
        ...(prior[PATIENT_FOLLOWUP_KEY] || {}),
        ob_care: label,
      },
    },
  };
}

/** Question ids already answered — the adaptive engine must not re-ask them. */
export function answeredFollowUpQuestionIds(form) {
  const ids = new Set();
  for (const answers of Object.values(form?.medFollowUps || {})) {
    Object.keys(answers || {}).forEach((id) => ids.add(id));
  }
  if (form?.obCare) ids.add("ob_care");
  return [...ids];
}

/** Profile shape consumed by profileToExtracted / enrichAnalysisWithIntake. */
export function reviewProfileFromForm(form) {
  const newMed = String(form.newMedication || "").trim() || null;
  const others = [...(form.medications || [])];
  const medications = [];
  if (newMed) medications.push(newMed);
  for (const name of others) {
    if (!medications.some((item) => sameName(item, name))) medications.push(name);
  }
  const profile = {
    medications,
    age: form.age ?? null,
    sex: form.sex ?? null,
    pregnant: form.pregnant,
    breastfeeding: form.breastfeeding,
    menopausal: form.menopausal,
    allergies: [...(form.allergies || [])],
    allergies_reviewed: Boolean(form.allergiesReviewed || (form.allergies || []).length),
    labs: { ...(form.labs || {}) },
    medFollowUps: { ...(form.medFollowUps || {}) },
  };
  if (newMed) profile.newMedication = newMed;
  if (form.allergyDetails) profile.allergyDetails = form.allergyDetails;
  if (form.allergyDetailsByMed) profile.allergyDetailsByMed = form.allergyDetailsByMed;
  if (form.obCare) profile.obCare = form.obCare;
  return profile;
}

/**
 * Merge `/api/extract/case` output (conversational input) into the form.
 * Returns the next form plus human-readable labels of what was captured so the
 * chat can acknowledge which fields were filled in.
 */
export function mergeExtractedIntoForm(form, extracted) {
  let next = { ...form };
  const captured = [];

  // Heuristic extraction can echo whole sentences back as "medications" —
  // only accept short, name-like candidates for the confirmed med list.
  const meds = (extracted?.medications || [])
    .map((name) => String(name || "").trim())
    .filter((name) => name
      && name.length <= 60
      && name.split(/\s+/).length <= 6);
  if (meds.length) {
    for (const name of meds) next = addMedicationToForm(next, name);
    next.medsConfirmed = true;
    captured.push(`medications (${meds.join(", ")})`);
  }

  const age = parseReviewAge(extracted?.age);
  if (age != null) {
    next.age = age;
    captured.push(`age ${age}`);
  }

  const sex = String(extracted?.sex || "").trim().toLowerCase();
  if (sex === "male" || sex === "female") {
    next.sex = sex;
    captured.push(sex === "male" ? "sex (male)" : "sex (female)");
    if (sex === "male") {
      next.pregnant = false;
      next.breastfeeding = false;
      next.reproductiveDone = false;
      next.obCare = null;
    }
  }

  const hasReproductive = extracted?.pregnant != null
    || extracted?.breastfeeding != null
    || extracted?.menopausal != null;
  if (hasReproductive && next.sex === "female") {
    next.pregnant = Boolean(extracted?.pregnant);
    next.breastfeeding = Boolean(extracted?.breastfeeding);
    next.menopausal = Boolean(extracted?.menopausal);
    next.reproductiveDone = true;
    if (next.pregnant) captured.push("pregnant");
    else if (next.breastfeeding) captured.push("breastfeeding");
    else if (next.menopausal) captured.push("postmenopausal");
  }

  const allergies = (extracted?.allergies || [])
    .map((item) => (typeof item === "string" ? item.trim() : item))
    .filter(Boolean);
  if (allergies.length) {
    const existing = new Set(
      (next.allergies || []).map((item) => String(
        typeof item === "string" ? item : item?.allergy || item?.reported_allergen || ""
      ).toLowerCase())
    );
    const merged = [...(next.allergies || [])];
    for (const item of allergies) {
      const label = String(typeof item === "string" ? item : item?.allergy || "").toLowerCase();
      if (label && !existing.has(label)) {
        merged.push(item);
        existing.add(label);
      }
    }
    next.allergies = merged;
    next.allergiesReviewed = true;
    captured.push("allergies");
  }

  const labs = extracted?.labs || {};
  const labEntries = Object.entries(labs)
    .filter(([, value]) => typeof value === "number" && Number.isFinite(value));
  if (labEntries.length) {
    next.labs = { ...(next.labs || {}) };
    for (const [key, value] of labEntries) next.labs[key] = value;
    captured.push("lab results");
  }

  return { form: next, captured };
}

/** Medication names from a full analysis payload (file upload prefill). */
export function medicationNamesFromAnalysis(analysis) {
  const rows = analysis?.summary?.medications
    || analysis?.result?.medications
    || [];
  const names = [];
  for (const row of rows) {
    const name = typeof row === "string"
      ? row.trim()
      : String(row?.generic_name || row?.raw_name || row?.name || "").trim();
    if (name && !names.some((item) => sameName(item, name))) names.push(name);
  }
  return names;
}
