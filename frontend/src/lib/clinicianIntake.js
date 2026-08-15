import { annotateAllergiesForAnalysis } from "./adaptiveIntake.js";
import { intakeFromExtracted } from "./conversation.js";

/** Map ReviewIntakeFlow profile → analyzeManual payload. */
export function profileToExtracted(profile) {
  const conditions = [...(profile.conditions || [])];
  for (const answers of Object.values(profile.medFollowUps || {})) {
    if (answers?.indication && !conditions.includes(answers.indication)) {
      conditions.push(answers.indication);
    }
  }
  const allergyDetails = profile.allergyDetails || {};
  const allergies = annotateAllergiesForAnalysis(
    profile.allergies || [],
    allergyDetails,
    {
      allergyDetailsByMed: profile.allergyDetailsByMed,
      medFollowUps: profile.medFollowUps,
    }
  );
  return {
    medications: profile.medications || [],
    age: profile.age ?? null,
    sex: profile.sex ?? null,
    pregnant: profile.pregnant,
    breastfeeding: profile.breastfeeding,
    menopausal: profile.menopausal,
    allergies,
    allergies_reviewed: Boolean(profile.allergies_reviewed || allergies.length),
    labs: profile.labs || {},
    weight_kg: profile.weight_kg ?? profile.vitals?.weight_kg ?? null,
    conditions,
    allergyDetails,
    medFollowUps: profile.medFollowUps || {},
    obCare: profile.obCare ?? null,
  };
}

export function intakePayloadFromProfile(profile) {
  return intakeFromExtracted(profileToExtracted(profile));
}
