/**
 * Adaptive patient intake helpers.
 *
 * Allergy reaction UX remains client-side. Lab panels and medication follow-ups
 * are preferably driven by the backend adaptive trigger engine
 * (`/api/intake/adaptive`) using DailyMed + patient context. The local lab
 * heuristics below are a fallback when the engine is unavailable.
 */

function normalizeMedName(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s\-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function medMatches(name, patterns) {
  const n = normalizeMedName(name);
  return patterns.some((p) => n === p || n.startsWith(`${p} `) || n.includes(` ${p}`) || n.includes(p));
}

const ALLERGY_CLASS_RULES = [
  {
    id: "fluoroquinolones",
    label: "Fluoroquinolones",
    patterns: [
      "ciprofloxacin",
      "levofloxacin",
      "moxifloxacin",
      "ofloxacin",
      "delafloxacin",
      "gemifloxacin",
      "norfloxacin",
    ],
  },
  {
    id: "salicylates",
    label: "Salicylates",
    patterns: [
      "aspirin",
      "salicylic acid",
      "salicylate",
      "bismuth subsalicylate",
      "salsalate",
      "diflunisal",
      "magnesium salicylate",
    ],
  },
  {
    id: "penicillins",
    label: "Penicillins",
    patterns: [
      "amoxicillin",
      "ampicillin",
      "penicillin",
      "piperacillin",
      "oxacillin",
      "dicloxacillin",
      "nafcillin",
      "amoxicillin-clavulanate",
      "augmentin",
    ],
  },
  {
    id: "sulfonamides",
    label: "Sulfonamides",
    patterns: [
      "sulfamethoxazole",
      "trimethoprim",
      "sulfadiazine",
      "sulfasalazine",
      "bactrim",
      "septra",
    ],
  },
  {
    id: "cephalosporins",
    label: "Cephalosporins",
    patterns: [
      "cephalexin",
      "ceftriaxone",
      "cefuroxime",
      "cefdinir",
      "cefepime",
      "cefazolin",
      "cefpodoxime",
    ],
  },
  {
    id: "nsaids",
    label: "NSAIDs",
    patterns: [
      "ibuprofen",
      "naproxen",
      "meloxicam",
      "diclofenac",
      "ketorolac",
      "celecoxib",
      "indomethacin",
    ],
  },
  {
    id: "statins",
    label: "Statins",
    patterns: [
      "atorvastatin",
      "rosuvastatin",
      "simvastatin",
      "pravastatin",
      "lovastatin",
      "pitavastatin",
      "fluvastatin",
    ],
  },
];

/** Fallback lab heuristics when the adaptive engine is unreachable. */
const LAB_PANEL_RULES = [
  {
    id: "kidney",
    title: "Kidney Function",
    labs: [
      { key: "creatinine", label: "Creatinine", unit: "mg/dL", required: true },
    ],
    patterns: [
      "metformin",
      "lisinopril",
      "enalapril",
      "ramipril",
      "captopril",
      "losartan",
      "valsartan",
      "olmesartan",
      "spironolactone",
      "eplerenone",
      "furosemide",
      "bumetanide",
      "hydrochlorothiazide",
      "chlorthalidone",
      "apixaban",
      "rivaroxaban",
      "gabapentin",
      "pregabalin",
      "lithium",
      "digoxin",
      "allopurinol",
      "colchicine",
      "sulfamethoxazole",
      "trimethoprim",
      "methotrexate",
    ],
  },
  {
    id: "electrolytes",
    title: "Electrolytes",
    labs: [{ key: "potassium", label: "Potassium", unit: "mEq/L", required: true }],
    patterns: [
      "lisinopril",
      "enalapril",
      "ramipril",
      "losartan",
      "valsartan",
      "spironolactone",
      "eplerenone",
      "furosemide",
      "bumetanide",
      "hydrochlorothiazide",
      "chlorthalidone",
      "potassium",
    ],
  },
  {
    id: "diabetes",
    title: "Diabetes",
    labs: [{ key: "hba1c", label: "Hemoglobin A1c", unit: "%", required: true }],
    patterns: [
      "metformin",
      "insulin",
      "glipizide",
      "glyburide",
      "sitagliptin",
      "empagliflozin",
      "dapagliflozin",
      "canagliflozin",
      "semaglutide",
      "liraglutide",
      "dulaglutide",
      "pioglitazone",
    ],
  },
  {
    id: "liver",
    title: "Liver Function",
    labs: [
      { key: "ast", label: "AST", unit: "U/L", required: true },
      { key: "alt", label: "ALT", unit: "U/L", required: true },
    ],
    patterns: [
      "atorvastatin",
      "rosuvastatin",
      "simvastatin",
      "pravastatin",
      "lovastatin",
      "pitavastatin",
      "methotrexate",
      "amiodarone",
      "isoniazid",
      "valproate",
      "valproic acid",
    ],
  },
  {
    id: "cholesterol",
    title: "Cholesterol",
    labs: [
      { key: "ldl", label: "LDL", unit: "mg/dL", required: true },
      { key: "hdl", label: "HDL", unit: "mg/dL", required: false },
      { key: "triglycerides", label: "Triglycerides", unit: "mg/dL", required: false },
    ],
    patterns: [
      "atorvastatin",
      "rosuvastatin",
      "simvastatin",
      "pravastatin",
      "lovastatin",
      "pitavastatin",
      "ezetimibe",
      "evolocumab",
      "alirocumab",
    ],
  },
  {
    id: "coagulation",
    title: "Coagulation",
    labs: [{ key: "inr", label: "INR", unit: "", required: true }],
    patterns: ["warfarin", "coumadin"],
  },
];

export const ALLERGY_PROMPT =
  "Do you have allergies to any of these medications or medication classes?\n\n"
  + "Based on your medications, these allergies may be important to your review.";

export const LAB_PROMPT =
  "Some medications are reviewed more accurately with recent lab results.\n\n"
  + "Based on your medications and FDA labeling, these may be helpful. Enter what you have — skip anything you don’t.";

export const CONFIRM_PROMPT =
  "Before we continue, let's make sure I understood everything correctly.";

export const REVIEW_STEPS = [
  "Checking medication interactions",
  "Reviewing dosing recommendations",
  "Evaluating kidney and liver function",
  "Checking for contraindications",
  "Reviewing allergy risks",
  "Looking for duplicate therapies",
  "Reviewing monitoring recommendations",
  "Identifying opportunities to optimize therapy",
];

export const MED_FOLLOWUP_INTRO =
  "Based on your answers and medication labeling, I need a few more details before we finish.";

const CORE_REACTION_OPTIONS = [
  "Hives",
  "Rash",
  "Itching",
  "Swelling of the face, lips, tongue, or throat",
  "Trouble breathing or wheezing",
  "Anaphylaxis",
  "Nausea or vomiting",
  "Diarrhea",
];

const FLUOROQUINOLONE_REACTION_OPTIONS = ["Tendon pain or rupture"];

export const ALLERGY_REACTION_TIMING_OPTIONS = [
  "Within 1 hour",
  "1–24 hours",
  "More than 24 hours",
  "I don't remember",
];

export const ALLERGY_EMERGENCY_OPTIONS = [
  "I used an EpiPen®",
  "I went to the emergency department",
  "I was admitted to the hospital",
  "I called 911 or arrived by ambulance",
  "No emergency treatment",
];

export const ALLERGY_WHEN_OPTIONS = [
  "Within the past year",
  "1–5 years ago",
  "More than 5 years ago",
  "During childhood",
  "I don't remember",
];

export const ALLERGY_RECHALLENGE_OPTIONS = [
  "Yes, without problems",
  "Yes, and the reaction happened again",
  "No",
  "I'm not sure",
];

/** Adaptive reaction choices based on selected allergy labels. */
export function recommendAllergyReactionOptions(allergies) {
  const labels = (allergies || []).map((item) => String(item).toLowerCase());
  const options = [...CORE_REACTION_OPTIONS];
  if (labels.some((label) => label.includes("fluoroquinolone") || label.includes("ciprofloxacin") || label.includes("levofloxacin"))) {
    options.push(...FLUOROQUINOLONE_REACTION_OPTIONS);
  }
  options.push("Other");
  return options;
}

export function allergyReactionPrompt(options) {
  return (
    "What reaction did you have? (Select all that apply.)\n\n"
    + `(${options.join(" / ")})`
  );
}

export function allergyEmergencyPrompt() {
  return (
    "Did you receive emergency treatment because of this reaction? (Select all that apply.)\n\n"
    + `(${ALLERGY_EMERGENCY_OPTIONS.join(" / ")})`
  );
}

export function allergyTimingPrompt() {
  return (
    "About how long after taking the medication did the reaction occur?\n\n"
    + `(${ALLERGY_REACTION_TIMING_OPTIONS.join(" / ")})`
  );
}

export function allergyWhenPrompt() {
  return (
    "About how old were you when this reaction occurred?\n\n"
    + `(${ALLERGY_WHEN_OPTIONS.join(" / ")})`
  );
}

export function allergyRechallengePrompt() {
  return (
    "Have you taken this medication or a similar medication since then?\n\n"
    + `(${ALLERGY_RECHALLENGE_OPTIONS.join(" / ")})`
  );
}

/** Allergy class chips suggested by the current medication list. */
export function recommendAllergyOptions(medications) {
  const meds = medications || [];
  const seen = new Set();
  const options = [];
  for (const rule of ALLERGY_CLASS_RULES) {
    if (meds.some((med) => medMatches(med, rule.patterns)) && !seen.has(rule.id)) {
      seen.add(rule.id);
      options.push({ id: rule.id, label: rule.label, kind: "class" });
    }
  }
  options.push({ id: "nkda", label: "No known medication allergies", kind: "nkda" });
  options.push({ id: "other", label: "Other medication allergy", kind: "other" });
  return options;
}

/** Fallback lab panels when the adaptive engine is unavailable. */
export function recommendLabPanels(medications) {
  const meds = medications || [];
  const panels = [];
  for (const rule of LAB_PANEL_RULES) {
    if (meds.some((med) => medMatches(med, rule.patterns))) {
      panels.push({
        id: rule.id,
        title: rule.title,
        labs: rule.labs.map((lab) => ({ ...lab })),
      });
    }
  }
  return panels;
}

export function flattenLabFields(panels) {
  const seen = new Set();
  const fields = [];
  for (const panel of panels || []) {
    for (const lab of panel.labs || []) {
      if (!lab?.key || lab.key === "egfr" || seen.has(lab.key)) continue;
      seen.add(lab.key);
      fields.push({ ...lab, panel: panel.title });
    }
  }
  return fields;
}

/** Build API payload for the adaptive trigger engine. */
export function adaptiveIntakePayload(profile, { answeredQuestionIds = [] } = {}) {
  return {
    medications: profile?.medications || [],
    age: profile?.age ?? null,
    sex: profile?.sex ?? null,
    pregnant: profile?.pregnant ?? null,
    breastfeeding: profile?.breastfeeding ?? null,
    menopausal: profile?.menopausal ?? null,
    allergies: profile?.allergies || [],
    labs: profile?.labs || {},
    conditions: profile?.conditions || [],
    answered_question_ids: answeredQuestionIds,
    med_follow_ups: profile?.medFollowUps || {},
  };
}

export function reproductiveLabel(profile) {
  if (!profile || profile.sex !== "female") return null;
  if (profile.pregnant && profile.breastfeeding) return "Pregnant and breastfeeding";
  if (profile.pregnant) return "Pregnant";
  if (profile.breastfeeding) return "Breastfeeding";
  if (profile.menopausal) return "Postmenopausal";
  if ("pregnant" in profile || "menopausal" in profile) return "None of the above";
  return null;
}
