/**
 * Question-driven medication Q&A — Minimum Information Principle.
 *
 * After the medication is known, collect the question first. Only then ask for
 * facts that could materially change the answer. Do not reuse full review intake.
 */

export const MEDICATION_QUESTION_FOLLOW_UP =
  "Which medication is this about?\n\n"
  + "Type to search and pick it from the suggestions.";

export const MEDICATION_QUESTION_ASK =
  "What would you like to know about this medication?";

export const BROADER_REVIEW_OFFER =
  "Would you like me to review this medication more broadly "
  + "(interactions, dosing, labs, and other safety checks)?";

export const ANOTHER_QUESTION_OFFER =
  "Would you like to ask another medication question?";

export const HOW_TO_TAKE_PROMPT =
  "What would you like to know about taking it?";

/**
 * Top-level topics. Items with `children` drill into a second prompt.
 * Leaf items (or children) are answered immediately.
 */
export const SUGGESTED_QUESTION_TOPICS = [
  {
    id: "indication",
    label: "What's it for?",
    category: "indication",
  },
  {
    id: "how_to_take",
    label: "How do I take it?",
    prompt: HOW_TO_TAKE_PROMPT,
    children: [
      {
        id: "with_food",
        label: "Should I take this with food?",
        category: "administration",
      },
      {
        id: "timing",
        label: "When during the day should I take it?",
        category: "administration",
      },
      {
        id: "how_to_take_other",
        label: "Something else about how to take it…",
        category: "administration",
        freeText: true,
      },
    ],
  },
  {
    id: "with_other",
    label: "Can I take this with another medicine?",
    category: "interaction",
  },
  {
    id: "pregnancy",
    label: "Is this safe during pregnancy?",
    category: "pregnancy",
  },
  {
    id: "side_effect",
    label: "Could this be causing a side effect I'm noticing?",
    category: "side_effect",
  },
  {
    id: "labs",
    label: "What blood work do I need on this medicine?",
    category: "labs",
  },
  {
    id: "other",
    label: "Something else…",
    category: "other",
    freeText: true,
  },
];

/** Flat leaf suggestions (including nested how-to-take options). */
export const SUGGESTED_QUESTIONS = SUGGESTED_QUESTION_TOPICS.flatMap((topic) =>
  topic.children?.length ? topic.children : [topic]
);

/**
 * @param {string} id
 * @returns {object | null}
 */
export function findSuggestedQuestion(id) {
  for (const topic of SUGGESTED_QUESTION_TOPICS) {
    if (topic.id === id) return topic;
    for (const child of topic.children || []) {
      if (child.id === id) return child;
    }
  }
  return null;
}

/**
 * @typedef {{ id: string, prompt: string, options?: { id: string, label: string, value: any }[], freeText?: boolean, placeholder?: string }} Gate
 */

/**
 * Classify free-text / suggested question into a category used for gates.
 * @param {string} questionText
 * @param {string | null} questionId
 */
export function classifyMedicationQuestion(questionText, questionId = null) {
  if (questionId && questionId !== "other" && questionId !== "how_to_take_other") {
    const hit = findSuggestedQuestion(questionId);
    if (hit?.category) return hit.category;
  }
  const q = String(questionText || "").toLowerCase();
  if (/pregnan|pregnant|trimester/.test(q)) return "pregnancy";
  if (/breastfeed|nursing|lactat/.test(q)) return "lactation";
  if (/what('?s| is) it for|used for|indication|what does .+ (do|treat)/.test(q)) {
    return "indication";
  }
  if (/with food|empty stomach|before meals|after meals|how (do|should) i take|when (do|should) i take|time of day/.test(q)) {
    return "administration";
  }
  if (/ibuprofen|advil|motrin|tylenol|acetaminophen|with (my |another |other )?|interaction|together/.test(q)) {
    return "interaction";
  }
  if (/blood work|lab(s)?|monitor|liver|kidney|egfr|creatinine|ast|alt/.test(q)) {
    return "labs";
  }
  if (/side effect|dry lips|rash|nausea|dizzy|causing|symptom/.test(q)) {
    return "side_effect";
  }
  return "other";
}

/**
 * Gates still needed under the Minimum Information Principle.
 * Only returns questions whose answers could materially change the reply.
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
    // Explicit null (e.g. "unsure") counts as answered.
    return known[id] === undefined || known[id] === "";
  }

  if (category === "administration" || category === "indication") {
    // Label usually answers indication / with-food / timing; no demographics required.
    return gates;
  }

  if (category === "interaction") {
    const otherInQuestion = extractOtherMedicationFromQuestion(questionText, medication);
    if (!otherInQuestion && need("other_medication")) {
      gates.push({
        id: "other_medication",
        prompt: "Which other medicine are you asking about taking with this one?",
        freeText: true,
        placeholder: "e.g. ibuprofen",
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
    if (need("currently_taking")) {
      gates.push({
        id: "currently_taking",
        prompt: `Are you currently taking ${medication}?`,
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No — considering it", value: false },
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
    if (need("currently_taking")) {
      gates.push({
        id: "currently_taking",
        prompt: `Are you currently taking ${medication}?`,
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No — considering it", value: false },
        ],
      });
    }
    return gates;
  }

  if (category === "side_effect") {
    if (need("currently_taking")) {
      gates.push({
        id: "currently_taking",
        prompt: `Are you currently taking ${medication}?`,
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No", value: false },
        ],
      });
    }
    if (need("symptom") && !/side effect|dry|rash|nausea|dizzy|symptom/i.test(questionText || "")) {
      gates.push({
        id: "symptom",
        prompt: "What symptom are you noticing?",
        freeText: true,
        placeholder: "e.g. dry lips",
      });
    }
    if (need("symptom_onset")) {
      gates.push({
        id: "symptom_onset",
        prompt: "When did this start relative to the medicine?",
        options: [
          { id: "days", label: "Within a few days of starting", value: "within_days" },
          { id: "weeks", label: "After weeks or longer", value: "weeks_or_more" },
          { id: "unsure", label: "Not sure", value: "unsure" },
        ],
      });
    }
    return gates;
  }

  if (category === "labs") {
    if (need("currently_taking")) {
      gates.push({
        id: "currently_taking",
        prompt: `Are you currently taking ${medication}?`,
        options: [
          { id: "yes", label: "Yes", value: true },
          { id: "no", label: "No — about to start", value: false },
        ],
      });
    }
    if (need("indication")) {
      gates.push({
        id: "indication",
        prompt: "What is this medicine mainly for, if you know?",
        freeText: true,
        placeholder: "e.g. rheumatoid arthritis",
      });
    }
    if (need("has_labs")) {
      gates.push({
        id: "has_labs",
        prompt: "Do you have any recent lab results to share?",
        options: [
          { id: "yes", label: "Yes — I'll type key values", value: true },
          { id: "no", label: "No / skip for now", value: false },
        ],
      });
    }
    if (known.has_labs === true && need("lab_notes")) {
      gates.push({
        id: "lab_notes",
        prompt: "Enter any lab values you have (for example creatinine, AST, ALT).",
        freeText: true,
        placeholder: "e.g. creatinine 1.2, AST 40",
      });
    }
    return gates;
  }

  // other — only ask if we're unsure they're on the medicine
  if (need("currently_taking")) {
    gates.push({
      id: "currently_taking",
      prompt: `Are you currently taking ${medication}?`,
      options: [
        { id: "yes", label: "Yes", value: true },
        { id: "no", label: "No", value: false },
      ],
    });
  }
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
    // Common OTC names alone
    const otc = q.match(/\b(ibuprofen|advil|motrin|naproxen|aleve|acetaminophen|tylenol|aspirin)\b/i);
    if (otc && otc[1].toLowerCase() !== med) return otc[1];
    return null;
  }
  const other = match[1].trim();
  const otherLower = other.toLowerCase();
  if (otherLower === med) return null;
  // Ignore placeholders like "another medicine" / "other drug"
  if (
    /^(another|other|this|that|my|a|an|some)\b/.test(otherLower)
    || /^(food|meals|water|milk|medicine|medication|medications|drug|drugs|med|meds)$/.test(otherLower)
    || /^(another|other)\s+(medicine|medication|drug|med)s?$/.test(otherLower)
  ) {
    return null;
  }
  return other;
}

/**
 * Apply a gate answer into facts; may prefill derived fields.
 */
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
