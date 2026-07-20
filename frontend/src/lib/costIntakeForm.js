/**
 * Progressive form state for "I'm looking for a lower-cost medication or alternative".
 * Collects a medication list, then hands off to runCostLookup.
 */

export function emptyCostForm(initialMedications = []) {
  return {
    medications: (initialMedications || [])
      .map((name) => String(name || "").trim())
      .filter(Boolean),
    medsConfirmed: false,
  };
}

function sameName(a, b) {
  return String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
}

export function addCostMedication(form, name) {
  const canonical = String(name || "").trim();
  if (!canonical) return form;
  if (form.medications.some((item) => sameName(item, canonical))) return form;
  return { ...form, medications: [...form.medications, canonical] };
}

export function removeCostMedication(form, name) {
  return {
    ...form,
    medications: form.medications.filter((item) => !sameName(item, name)),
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

export function visibleCostCards(form, { answered = false } = {}) {
  const cards = [];
  const medsDone = form.medsConfirmed && form.medications.length > 0;
  cards.push({ id: "medications", complete: medsDone });
  if (!medsDone) return markCards(cards);
  // Submit stays available after results for re-run; after-options render inside it.
  cards.push({ id: "submit", complete: false, answered: Boolean(answered) });
  return markCards(cards);
}

export function costFormReadyToSubmit(form) {
  return form.medsConfirmed && form.medications.length > 0;
}

export function costProfileFromForm(form) {
  return { medications: [...(form.medications || [])] };
}
