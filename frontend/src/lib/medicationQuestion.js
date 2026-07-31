/**
 * Question-driven medication Q&A — Minimum Information Principle.
 *
 * Medication-first, topic-driven navigation. Only ask follow-ups that could
 * materially change the answer. Do not reuse full review intake.
 */

export const MEDICATION_QUESTION_FOLLOW_UP =
  "Which medication do you have a question about?\n\n"
  + "Type to search and pick from suggestions, or upload a photo or PDF of your prescription.";

/** @param {string} medication */
export function medicationQuestionAsk(medication) {
  const name = String(medication || "this medication").trim();
  return `How can I help you with ${name}?`;
}

export const ASK_OWN_QUESTION = {
  id: "other",
  label: "Ask your own question…",
  category: "other",
  freeText: true,
};

/** @type {import("./medicationQuestion.js").Topic[]} */
export const MEDICATION_QUESTION_TOPICS = [
  {
    id: "indication",
    label: "What's it for?",
    description: "Help me understand why I'm taking this medication.",
    prompt: "What would you like to know about what this medication is for?",
    children: [
      { id: "why_prescribed", label: "Why was I prescribed this?", category: "indication" },
      { id: "what_treats", label: "What does it treat?", category: "indication" },
      { id: "how_works", label: "How does it work?", category: "indication" },
      { id: "when_starts", label: "How long before it starts working?", category: "indication" },
      { id: "how_long_take", label: "How long will I need to take it?", category: "indication" },
      { id: "if_stop", label: "What happens if I stop taking it?", category: "indication" },
    ],
  },
  {
    id: "how_to_take",
    label: "How do I take it?",
    description: "Help me take this medication correctly.",
    prompt: "What would you like to know about how to take it?",
    children: [
      { id: "with_food", label: "With or without food?", category: "administration" },
      { id: "best_time", label: "Best time of day", category: "administration" },
      { id: "morning_night", label: "Morning or night?", category: "administration" },
      {
        id: "missed_dose",
        label: "Missed dose",
        category: "administration",
        questionText: "What should I do if I miss a dose?",
      },
      {
        id: "forgot_today",
        label: "Forgot today's dose",
        category: "administration",
        questionText: "I forgot to take my dose today. What should I do?",
      },
      { id: "took_too_much", label: "Took too much", category: "administration" },
      { id: "crush_split", label: "Crush or split it?", category: "administration" },
      { id: "open_capsule", label: "Can I open the capsule?", category: "administration" },
      { id: "storage", label: "Storage instructions", category: "administration" },
      { id: "travel", label: "Traveling with this medication", category: "administration" },
    ],
  },
  {
    id: "safety",
    label: "Safety",
    description: "Help me understand the risks.",
    prompt: "What safety question do you have?",
    children: [
      { id: "side_effects", label: "Side effects", category: "side_effect" },
      { id: "serious_warnings", label: "Serious warning signs", category: "side_effect" },
      { id: "pregnancy", label: "Pregnancy", category: "pregnancy" },
      { id: "breastfeeding", label: "Breastfeeding", category: "lactation" },
      { id: "fertility", label: "Fertility", category: "pregnancy" },
      { id: "can_stop", label: "Can I stop taking it?", category: "indication" },
      { id: "addictive", label: "Is this medication addictive?", category: "other" },
      { id: "call_doctor", label: "When should I call my doctor?", category: "other" },
      { id: "go_to_er", label: "When should I go to the emergency room?", category: "other" },
    ],
  },
  {
    id: "interactions",
    label: "Can I take it with…",
    description:
      "Help me determine whether this medication can be combined with other medications, "
      + "food, alcohol, vitamins, or supplements.",
    prompt: "What do you want to combine with this medication?",
    children: [
      { id: "with_rx", label: "Another prescription medication", category: "interaction" },
      {
        id: "with_tylenol",
        label: "Tylenol",
        category: "interaction",
        questionText: "Can I take this with Tylenol (acetaminophen)?",
      },
      {
        id: "with_ibuprofen",
        label: "Ibuprofen",
        category: "interaction",
        questionText: "Can I take this with ibuprofen?",
      },
      {
        id: "with_aspirin",
        label: "Aspirin",
        category: "interaction",
        questionText: "Can I take this with aspirin?",
      },
      {
        id: "with_cold_allergy",
        label: "Cold or allergy medicine",
        category: "interaction",
        questionText: "Can I take this with cold or allergy medicine?",
      },
      {
        id: "with_vitamins",
        label: "Vitamins",
        category: "interaction",
        questionText: "Can I take this with vitamins?",
      },
      {
        id: "with_supplements",
        label: "Supplements",
        category: "interaction",
        questionText: "Can I take this with supplements?",
      },
      {
        id: "with_herbal",
        label: "Herbal products",
        category: "interaction",
        questionText: "Can I take this with herbal products?",
      },
      {
        id: "with_alcohol",
        label: "Alcohol",
        category: "interaction",
        questionText: "Can I drink alcohol while taking this?",
      },
      {
        id: "with_cbd",
        label: "Marijuana or CBD",
        category: "interaction",
        questionText: "Can I use marijuana or CBD while taking this?",
      },
      {
        id: "with_food_interaction",
        label: "Food",
        category: "interaction",
        questionText: "Are there any foods I should avoid while taking this?",
      },
      {
        id: "with_caffeine",
        label: "Coffee or caffeine",
        category: "interaction",
        questionText: "Can I have coffee or caffeine while taking this?",
      },
      {
        id: "with_vaccines",
        label: "Vaccines",
        category: "interaction",
        questionText: "Can I get vaccines while taking this?",
      },
    ],
  },
  {
    id: "monitoring",
    label: "Monitoring",
    description: "Help me understand recommended monitoring while taking this medication.",
    prompt: "What would you like to know about monitoring?",
    children: [
      { id: "labs_needed", label: "What blood work do I need?", category: "labs" },
      { id: "labs_how_often", label: "How often should I have labs?", category: "labs" },
      { id: "how_know_working", label: "How do I know it's working?", category: "labs" },
      { id: "follow_up_appts", label: "What follow-up appointments do I need?", category: "labs" },
      { id: "symptoms_monitor", label: "What symptoms should I monitor?", category: "side_effect" },
      { id: "monitoring_duration", label: "How long will I need monitoring?", category: "labs" },
    ],
  },
];

/** @deprecated use MEDICATION_QUESTION_TOPICS */
export const SUGGESTED_QUESTION_TOPICS = MEDICATION_QUESTION_TOPICS;

/** Flat leaf suggestions across all topics. */
export const SUGGESTED_QUESTIONS = MEDICATION_QUESTION_TOPICS.flatMap((topic) =>
  topic.children || []
);

/**
 * @param {"topics" | string} menu
 * @returns {object[]}
 */
export function choicesForMedicationQuestionMenu(menu) {
  if (menu === "topics") {
    return [...MEDICATION_QUESTION_TOPICS, ASK_OWN_QUESTION];
  }
  const topic = MEDICATION_QUESTION_TOPICS.find((item) => item.id === menu);
  if (!topic?.children?.length) return [ASK_OWN_QUESTION];
  return [...topic.children, ASK_OWN_QUESTION];
}

/**
 * @param {string} id
 * @returns {object | null}
 */
export function findSuggestedQuestion(id) {
  if (id === ASK_OWN_QUESTION.id) return ASK_OWN_QUESTION;
  for (const topic of MEDICATION_QUESTION_TOPICS) {
    if (topic.id === id) return topic;
    for (const child of topic.children || []) {
      if (child.id === id) return child;
    }
  }
  return null;
}

/**
 * @param {object} suggestion
 * @param {string} medication
 */
export function questionTextForSuggestion(suggestion, medication) {
  if (suggestion.questionText) return suggestion.questionText;
  const label = String(suggestion.label || "").trim();
  if (label.endsWith("?")) return label;
  const med = String(medication || "this medication").trim();
  return `What should I know about ${label.toLowerCase()} while taking ${med}?`;
}

/**
 * @typedef {{ id: string, prompt: string, options?: { id: string, label: string, value: any }[], freeText?: boolean, placeholder?: string }} Gate
 */

/**
 * Classify free-text / suggested question into a category used for gates.
 * @param {string} questionText
 * @param {string | null} questionId
 */
/**
 * Resolve a suggested-question id from explicit selection or question wording.
 * Keeps post-review and chip flows aligned with backend topic_gap inference.
 *
 * @param {string} questionText
 * @param {string | null | undefined} questionId
 * @returns {string | null}
 */
export function resolveMedicationQuestionId(questionText, questionId = null) {
  const explicit = String(questionId || "").trim();
  if (explicit && explicit !== "other") return explicit;

  const q = String(questionText || "").toLowerCase();
  if (!q) return null;

  if (/\b(with|without)\s+food\b|empty stomach|before meals|after meals/.test(q)) {
    return "with_food";
  }
  if (
    /\bstor(e|age)\b|room temperature|refrigerat|how (do|should) i store|where (should|do) i (keep|store)|how (do|should) i keep/.test(q)
  ) {
    return "storage";
  }
  if (
    /\bmiss(?:ed)?(?: a)? dose\b|forgot(?:ten)?(?: to take)?(?: my| today's)?(?: dose)?|skip(?:ped)?(?: my| today's)? dose|forgot to take/.test(q)
  ) {
    return /\btoday\b/.test(q) ? "forgot_today" : "missed_dose";
  }
  if (/\btravel|airport|flying|flight|vacation\b/.test(q)) {
    return "travel";
  }
  if (/\bbest time\b|time of day/.test(q)) {
    return "best_time";
  }
  if (/\bmorning\b.*\bnight\b|\bnight\b.*\bmorning\b/.test(q)) {
    return "morning_night";
  }
  if (/\bcrush|split\b/.test(q)) {
    return "crush_split";
  }
  if (/\bopen the capsule\b|\bopen.*capsule\b/.test(q)) {
    return "open_capsule";
  }
  if (/\btoo much\b|overdose/.test(q)) {
    return "took_too_much";
  }

  for (const suggestion of SUGGESTED_QUESTIONS) {
    const label = String(suggestion.label || "").toLowerCase();
    if (!label) continue;
    if (q.includes(label)) return suggestion.id;
  }
  return null;
}

/**
 * Review-specific follow-ups that need full analysis context, not single-med label Q&A.
 * @param {string} question
 */
export function isReviewMetaFollowUpQuestion(question) {
  const q = String(question || "").toLowerCase();
  return (
    /how much does|cost each month|cost compared|cheaper alternative/.test(q)
    || /still necessary|safer or simpler option/.test(q)
    || /why does the review suggest|flagged for an interaction\?/.test(q)
    || /what lab results would help review/.test(q)
  );
}

export function classifyMedicationQuestion(questionText, questionId = null) {
  if (questionId === "experiencing_side_effect") return "side_effect";
  if (questionId && questionId !== "other") {
    const hit = findSuggestedQuestion(questionId);
    if (hit?.category) return hit.category;
  }
  const q = String(questionText || "").toLowerCase();
  if (/pregnan|pregnant|trimester|fertil/.test(q)) return "pregnancy";
  if (/breastfeed|nursing|lactat/.test(q)) return "lactation";
  if (
    /what('?s| is) it for|used for|indication|prescribed|what does .+ (do|treat)|how does .+ work|how long before|how long will i need|stop taking|what happens if i stop/.test(q)
  ) {
    return "indication";
  }
  if (
    /with food|without food|empty stomach|before meals|after meals|how (do|should) i take|when (do|should) i take|time of day|morning|night|missed dose|forgot|too much|overdose|crush|split|open the capsule|storage|travel/.test(q)
  ) {
    return "administration";
  }
  if (
    /ibuprofen|advil|motrin|tylenol|acetaminophen|aspirin|alcohol|cbd|marijuana|caffeine|coffee|vitamin|supplement|herbal|vaccine|cold medicine|allergy medicine|with (my |another |other )?|interaction|together|combine|avoid.*food/.test(q)
  ) {
    return "interaction";
  }
  if (
    /blood work|lab(s)?|monitor|liver|kidney|egfr|creatinine|ast|alt|follow-up appointment|how often.*lab|how do i know it'?s working/.test(q)
  ) {
    return "labs";
  }
  if (/side effect|warning sign|dry lips|rash|nausea|dizzy|causing|symptom|emergency room|call my doctor|addictive/.test(q)) {
    return "side_effect";
  }
  return "other";
}

/**
 * Gates still needed under the Minimum Information Principle.
 *
 * Educational / intent-driven only. Do not ask adherence or symptom-timeline
 * questions here — those belong to the "I'm experiencing a side effect" workflow.
 *
 * @param {{ medication: string, questionText: string, questionId?: string | null, facts?: Record<string, any> }} input
 * @returns {Gate[]}
 */
export function requiredGatesForMedicationQuestion({
  medication,
  questionText,
  questionId = null,
  facts = {},
}) {
  const category = classifyMedicationQuestion(questionText, questionId);
  const gates = [];
  const known = facts || {};

  function need(id) {
    return known[id] === undefined || known[id] === "";
  }

  if (
    category === "administration"
    || category === "indication"
    || category === "side_effect"
    || category === "other"
  ) {
    // Label / evidence answers these without demographics or causality intake.
    return gates;
  }

  if (category === "interaction") {
    const otherInQuestion = extractOtherMedicationFromQuestion(questionText, medication);
    if (!otherInQuestion && need("other_medication")) {
      gates.push({
        id: "other_medication",
        prompt: "Which other medicine are you asking about taking with this one?",
        freeText: true,
        placeholder: "Type to search, then pick a medication…",
      });
    }
    return gates;
  }

  if (category === "pregnancy") {
    if (need("about_self")) {
      gates.push({
        id: "about_self",
        prompt: "Is this question about you?",
        options: [
          { id: "yes", label: "Yes, about me", value: true },
          { id: "no", label: "No, about someone else", value: false },
        ],
      });
    }
    if (known.about_self !== false && need("pregnant")) {
      gates.push({
        id: "pregnant",
        prompt: "Are you pregnant right now?",
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No", value: false },
          { id: "unsure", label: "I'm not sure", value: null },
        ],
      });
    }
    return gates;
  }

  if (category === "lactation") {
    if (need("breastfeeding")) {
      gates.push({
        id: "breastfeeding",
        prompt: "Are you currently breastfeeding?",
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No", value: false },
        ],
      });
    }
    return gates;
  }

  // Monitoring / labs: answer from label guidance. Do not collect the user's
  // lab values or indication here — that belongs in a full medication review.
  return gates;
}

/**
 * @param {string} questionText
 * @param {string} medication
 * @returns {string | null}
 */
export function extractOtherMedicationFromQuestion(questionText, medication) {
  const q = String(questionText || "");
  const med = String(medication || "").toLowerCase();
  const match = q.match(
    /\b(?:with|and|plus)\s+([A-Za-z][A-Za-z0-9-]{2,}(?:\s+[A-Za-z][A-Za-z0-9-]{2,})?)/i
  );
  if (!match) {
    const otc = q.match(/\b(ibuprofen|advil|motrin|naproxen|aleve|acetaminophen|tylenol|aspirin)\b/i);
    if (otc && otc[1].toLowerCase() !== med) return otc[1];
    return null;
  }
  const other = match[1].trim();
  const otherLower = other.toLowerCase();
  if (otherLower === med) return null;
  if (
    /^(another|other|this|that|my|a|an|some)\b/.test(otherLower)
    || /^(food|meals|water|milk|medicine|medication|medications|drug|drugs|med|meds)$/.test(otherLower)
    || /^(another|other)\s+(medicine|medication|drug|med)s?$/.test(otherLower)
  ) {
    return null;
  }
  return other;
}

export function applyGateAnswer(facts, gateId, value, questionText, medication) {
  const next = { ...facts, [gateId]: value };
  if (gateId === "other_medication" && value) {
    next.other_medication = String(value).trim();
  }
  const inferred = extractOtherMedicationFromQuestion(questionText, medication);
  if (inferred && !next.other_medication) {
    next.other_medication = inferred;
  }
  return next;
}

export function nextGate(plan) {
  return (plan || [])[0] || null;
}
