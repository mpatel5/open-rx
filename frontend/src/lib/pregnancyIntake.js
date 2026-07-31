/**
 * When to ask pregnancy / breastfeeding intake questions.
 * Matches backend.services.data_availability.patient_data.PREGNANCY_MAX_AGE (55).
 */

export const PREGNANCY_MAX_AGE = 55;

export function pregnancyIntakeApplicable(profile) {
  const sex = String(profile?.sex || "").toLowerCase();
  if (sex !== "female") return false;
  const age = profile?.age;
  if (age != null && Number(age) >= PREGNANCY_MAX_AGE) return false;
  return true;
}

/** Skip reproductive chips for post–childbearing-age patients (form state). */
export function applyReproductiveIntakeSkip(form) {
  return {
    ...form,
    pregnant: false,
    breastfeeding: false,
    menopausal: form.menopausal ?? null,
    reproductiveDone: true,
    obCare: null,
  };
}

/** Same defaults on a profile object (conversational intake). */
export function applyReproductiveIntakeSkipProfile(profile) {
  return {
    ...profile,
    pregnant: false,
    breastfeeding: false,
    obCare: null,
  };
}
