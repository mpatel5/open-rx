/**
 * Progressive form state for "I'm experiencing a side effect".
 * Collects medication → symptom → timing, then builds the same grounded
 * question PatientHome previously sent to streamMedicationQuestion.
 */

import {
  SIDE_EFFECT_AFTER_OPTIONS,
  SIDE_EFFECT_SYMPTOM_OPTIONS,
  SIDE_EFFECT_TIMING_OPTIONS,
  buildSideEffectQuestion,
  sideEffectSymptomPhrase,
  sideEffectTimingPhrase,
} from "./sideEffectFlow.js";

export function emptySeForm() {
  return {
    medication: null,
    medConfirmed: false,
    symptom: null,
    symptomOther: "",
    timing: null,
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

export function visibleSeCards(form, { answered = false } = {}) {
  const cards = [];
  const add = (id, complete, extra = {}) => {
    cards.push({ id, complete, ...extra });
    return complete;
  };

  if (!add("medication", form.medConfirmed && Boolean(form.medication))) {
    return markCards(cards);
  }

  const otherPending = form.symptom
    && (form.symptom.id === "other" || form.symptom.freeText)
    && !String(form.symptomOther || "").trim()
    && (!form.symptom.label || form.symptom.label === "Something else…");
  const symptomDone = Boolean(form.symptom) && !otherPending;
  if (!add("symptom", symptomDone)) {
    return markCards(cards);
  }

  if (!add("timing", Boolean(form.timing))) {
    return markCards(cards);
  }

  if (answered) {
    add("after", false);
  } else {
    add("ask", false);
  }
  return markCards(cards);
}

export function seFormReadyToAsk(form) {
  return Boolean(form.medication && form.symptom && form.timing);
}

export function seAskPayload(form) {
  const otherText = form.symptom?.id === "other" || form.symptom?.freeText
    ? (form.symptomOther || form.symptom?.label || "")
    : "";
  const question = buildSideEffectQuestion({
    medication: form.medication,
    symptom: form.symptom,
    timing: form.timing,
    otherText,
  });
  return {
    medication: form.medication,
    question,
  };
}

export function applySeMedication(form, name) {
  const medication = String(name || "").trim();
  if (!medication) return form;
  return {
    ...emptySeForm(),
    medication,
    medConfirmed: true,
  };
}

export function applySeSymptom(form, option) {
  if (!option) return form;
  if (option.freeText || option.id === "other") {
    return {
      ...form,
      symptom: { id: "other", label: option.label || "Something else…", freeText: true },
      symptomOther: "",
      timing: null,
    };
  }
  return {
    ...form,
    symptom: option,
    symptomOther: "",
    timing: null,
  };
}

export function applySeSymptomOther(form, text) {
  const trimmed = String(text || "").trim();
  if (!trimmed) return form;
  return {
    ...form,
    symptom: { id: "other", label: trimmed, freeText: true },
    symptomOther: trimmed,
    timing: null,
  };
}

export function applySeTiming(form, option) {
  if (!option) return form;
  return { ...form, timing: option };
}

export function clearSeAfterMedication(form) {
  return {
    medication: form.medication,
    medConfirmed: true,
    symptom: null,
    symptomOther: "",
    timing: null,
  };
}

export function seSymptomSummary(form) {
  if (!form.symptom) return "";
  if (form.symptom.id === "other" || form.symptom.freeText) {
    return form.symptomOther || form.symptom.label || "";
  }
  return form.symptom.label || sideEffectSymptomPhrase(form.symptom);
}

export function seTimingSummary(form) {
  if (!form.timing) return "";
  return form.timing.label || sideEffectTimingPhrase(form.timing);
}

export {
  SIDE_EFFECT_AFTER_OPTIONS,
  SIDE_EFFECT_SYMPTOM_OPTIONS,
  SIDE_EFFECT_TIMING_OPTIONS,
};
