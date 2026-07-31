/**
 * Progressive form state for "I have questions about a medication".
 * Collects medication → topic/question → MIP gates, then hands off to
 * streamMedicationQuestion via the same payload shape PatientHome used before.
 */

import {
  ASK_OWN_QUESTION,
  choicesForMedicationQuestionMenu,
  findSuggestedQuestion,
  medicationQuestionAsk,
  questionTextForSuggestion,
  requiredGatesForMedicationQuestion,
} from "./medicationQuestion.js";

export function emptyMqForm() {
  return {
    medication: null,
    medConfirmed: false,
    questionMenu: "topics",
    questionId: null,
    questionText: "",
    questionLabel: "",
    freeTextDraft: "",
    facts: {},
  };
}

function markCards(cards) {
  return cards.map((card, index) => ({
    ...card,
    status: card.complete
      ? "complete"
      : (index === cards.length - 1 ? "active" : "pending"),
  }));
}

/**
 * Ordered visible cards. Gates appear one at a time after a question is set.
 */
export function visibleMqCards(form) {
  const cards = [];
  const add = (id, complete, extra = {}) => {
    cards.push({ id, complete, ...extra });
    return complete;
  };

  if (!add("medication", form.medConfirmed && Boolean(form.medication))) {
    return markCards(cards);
  }

  if (!add("question", Boolean(form.questionText))) {
    return markCards(cards);
  }

  const gates = requiredGatesForMedicationQuestion({
    medication: form.medication,
    questionText: form.questionText,
    questionId: form.questionId,
    facts: form.facts || {},
  });
  for (const gate of gates) {
    if (!add(`gate:${gate.id}`, false, { gate })) {
      return markCards(cards);
    }
  }

  add("ask", false);
  return markCards(cards);
}

export function mqFormReadyToAsk(form) {
  const cards = visibleMqCards(form);
  return cards[cards.length - 1]?.id === "ask";
}

export function mqAskPayload(form) {
  return {
    medication: form.medication,
    question: form.questionText,
    questionId: form.questionId,
    facts: { ...(form.facts || {}) },
  };
}

export function applyMqMedication(form, name) {
  const medication = String(name || "").trim();
  if (!medication) return form;
  return {
    ...emptyMqForm(),
    medication,
    medConfirmed: true,
  };
}

export function applyMqTopicChoice(form, suggestion) {
  if (!suggestion) return form;
  if (suggestion.children?.length) {
    return {
      ...form,
      questionMenu: suggestion.id,
      questionId: null,
      questionText: "",
      questionLabel: "",
      freeTextDraft: "",
    };
  }
  if (suggestion.freeText || suggestion.id === ASK_OWN_QUESTION.id) {
    return {
      ...form,
      questionMenu: form.questionMenu,
      questionId: "other",
      questionText: "",
      questionLabel: suggestion.label || ASK_OWN_QUESTION.label,
      freeTextDraft: "",
    };
  }
  const questionText = questionTextForSuggestion(suggestion, form.medication);
  return {
    ...form,
    questionId: suggestion.id,
    questionText,
    questionLabel: suggestion.label || questionText,
    freeTextDraft: "",
    facts: {},
  };
}

export function applyMqFreeTextQuestion(form, text) {
  const questionText = String(text || "").trim();
  if (!questionText) return form;
  return {
    ...form,
    questionId: form.questionId || "other",
    questionText,
    questionLabel: questionText,
    freeTextDraft: "",
    facts: {},
  };
}

export function applyMqGateAnswer(form, gateId, value, displayLabel) {
  return {
    ...form,
    facts: {
      ...(form.facts || {}),
      [gateId]: value,
      ...(displayLabel != null ? { [`${gateId}__label`]: displayLabel } : {}),
    },
  };
}

export function clearMqQuestion(form) {
  return {
    ...form,
    questionMenu: "topics",
    questionId: null,
    questionText: "",
    questionLabel: "",
    freeTextDraft: "",
    facts: {},
  };
}

export function mqQuestionChoices(form) {
  return choicesForMedicationQuestionMenu(form.questionMenu || "topics");
}

export function mqQuestionPrompt(form) {
  if (form.questionMenu && form.questionMenu !== "topics") {
    const topic = findSuggestedQuestion(form.questionMenu);
    return topic?.prompt || medicationQuestionAsk(form.medication);
  }
  return medicationQuestionAsk(form.medication);
}

export { medicationQuestionAsk };
