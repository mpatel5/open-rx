/** Heuristic: does this follow-up look like a case amendment vs a question? */
export function looksLikeCaseUpdate(text) {
  const t = (text || "").trim();
  if (!t) return false;
  if (/\?\s*$/.test(t) && t.length < 160) return false;
  if (
    /^(why|what|how|when|where|who|is|are|can|should|does|do|explain|tell me)\b/i.test(t)
    && !/\b(add|also|update|change|now on|started|stopped|labs?|egfr|inr)\b/i.test(t)
  ) {
    return false;
  }
  return (
    /\b(add|also|update|change|instead|now on|started|stopped|discontinued|include|remove)\b/i.test(t)
    || /\b(mg|mcg|tablet|daily|bid|tid|egfr|creatinine|inr|potassium)\b/i.test(t)
    || /\b\d{1,3}\s*(yo|y\/o|year)/i.test(t)
    || (t.split("\n").length > 1 && t.length > 40)
  );
}

export function intakeFromExtracted(extracted) {
  return {
    medications: extracted.medications || [],
    name: extracted.name || null,
    age: extracted.age ?? null,
    sex: extracted.sex || null,
    pregnant: extracted.pregnant ?? null,
    breastfeeding: extracted.breastfeeding ?? null,
    menopausal: extracted.menopausal ?? null,
    conditions: extracted.conditions || [],
    allergies: extracted.allergies || [],
    allergies_reviewed: Boolean(
      extracted.allergies_reviewed || (extracted.allergies || []).length
    ),
    labs: extracted.labs || {},
    weight_kg: extracted.weight_kg ?? null,
  };
}
