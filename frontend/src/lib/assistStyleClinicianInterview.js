/**
 * ASSIST-inspired clinician interviewer (OpenRX).
 * Layout/scoring approach inspired by WHO ASSIST V3.0 feedback bands;
 * wording and scripts are original — not a WHO instrument reprint.
 */

import { assistRiskLabel } from "./assistStylePatientFeedback.js";

export const ASSIST_STYLE_SUBSTANCES = [
  { id: "tobacco", name: "Tobacco products", scoreKey: "tobacco" },
  { id: "alcohol", name: "Alcoholic beverages", scoreKey: "alcohol" },
  { id: "cannabis", name: "Cannabis", scoreKey: "cannabis" },
  { id: "cocaine", name: "Cocaine", scoreKey: "other" },
  { id: "stimulants", name: "Amphetamine-type stimulants", scoreKey: "other" },
  { id: "inhalants", name: "Inhalants", scoreKey: "other" },
  { id: "sedatives", name: "Sedatives or sleeping pills", scoreKey: "other" },
  { id: "hallucinogens", name: "Hallucinogens", scoreKey: "other" },
  { id: "opioids", name: "Opioids", scoreKey: "other" },
  { id: "other", name: "Other substances", scoreKey: "other" },
];

const FREQ_OPTIONS = [
  { value: 0, label: "Never", hint: "Not used in the last 3 months" },
  { value: 2, label: "Once or twice", hint: "1–2 times in the last 3 months" },
  { value: 3, label: "Monthly", hint: "1–3 times in one month" },
  { value: 4, label: "Weekly", hint: "1–4 times per week" },
  { value: 6, label: "Daily or almost daily", hint: "5–7 days per week" },
];

const URGE_OPTIONS = [
  { value: 0, label: "Never" },
  { value: 3, label: "Once or twice" },
  { value: 4, label: "Monthly" },
  { value: 5, label: "Weekly" },
  { value: 6, label: "Daily or almost daily" },
];

const PROBLEM_OPTIONS = [
  { value: 0, label: "Never" },
  { value: 4, label: "Once or twice" },
  { value: 5, label: "Monthly" },
  { value: 6, label: "Weekly" },
  { value: 7, label: "Daily or almost daily" },
];

const ROLE_OPTIONS = [
  { value: 0, label: "Never" },
  { value: 5, label: "Once or twice" },
  { value: 6, label: "Monthly" },
  { value: 7, label: "Weekly" },
  { value: 8, label: "Daily or almost daily" },
];

const YES_RECENCY_OPTIONS = [
  { value: 0, label: "No, never" },
  { value: 3, label: "Yes, but not in the past 3 months" },
  { value: 6, label: "Yes, in the past 3 months" },
];

const HARM_BY_ID = {
  tobacco: [
    "Breathing problems and chronic lung disease",
    "Heart disease, stroke, and high blood pressure",
    "Cancers",
    "Pregnancy and secondhand-smoke risks",
  ],
  alcohol: [
    "Injuries, accidents, and impaired judgment",
    "Liver, pancreas, and digestive disease",
    "Mood, memory, and relationship problems",
    "High blood pressure, stroke, and cancer risk",
  ],
  cannabis: [
    "Attention, memory, and motivation problems",
    "Anxiety or low mood in some people",
    "Breathing irritation with smoked products",
    "Higher psychosis risk with personal/family history",
  ],
  cocaine: [
    "Sleep disruption, weight loss, and heart strain",
    "Anxiety, paranoia, and mood swings",
    "Intense craving and lifestyle stress",
    "Cardiac events with heavy use",
  ],
  stimulants: [
    "Sleep disruption, appetite loss, and dehydration",
    "Anxiety, agitation, and paranoia",
    "Aggressive behavior and craving",
    "Cardiac and neurological risks with heavy use",
  ],
  inhalants: [
    "Dizziness, confusion, and coordination problems",
    "Sinus and breathing irritation",
    "Memory loss and mood changes",
    "Organ damage and overdose risk",
  ],
  sedatives: [
    "Drowsiness, falls, and memory problems",
    "Tolerance and withdrawal with regular use",
    "Dangerous combinations with alcohol or opioids",
    "Worsening anxiety or sleep over time",
  ],
  hallucinogens: [
    "Unpredictable perceptual changes",
    "Anxiety, panic, or paranoia",
    "Sleep disruption and mood swings",
    "Worsening of underlying mental illness",
  ],
  opioids: [
    "Drowsiness, constipation, and slowed breathing",
    "Tolerance, withdrawal, and craving",
    "Overdose risk, especially with sedatives or alcohol",
    "Relationship, work, and legal problems",
  ],
  other: [
    "Unpredictable effects depending on the substance",
    "Accident and judgment risks",
    "Mood and sleep changes",
    "Interactions with prescribed medicines",
  ],
};

export const ASSIST_STYLE_INTRO = {
  title: "ASSIST-style clinician interview",
  script: (
    "Thank you for answering a few questions about alcohol, tobacco, and other substances. "
    + "I will ask about lifetime use and the past three months. "
    + "For prescribed medicines, do not count use exactly as prescribed — "
    + "only use for other reasons, or more often / higher doses than prescribed."
  ),
  note: (
    "OpenRX interviewer aid inspired by WHO ASSIST feedback bands. "
    + "Not a WHO ASSIST reprint, not a diagnosis, and not a substitute for clinical judgment."
  ),
};

/**
 * @param {"tobacco"|"alcohol"|"other"} scoreKey
 * @param {number} score
 * @returns {"low"|"moderate"|"high"}
 */
export function assistStyleRiskFromScore(scoreKey, score) {
  const value = Number(score) || 0;
  if (scoreKey === "alcohol") {
    if (value <= 10) return "low";
    if (value <= 26) return "moderate";
    return "high";
  }
  if (value <= 3) return "low";
  if (value <= 26) return "moderate";
  return "high";
}

export function assistStyleIntervention(risk) {
  if (risk === "high") {
    return "Further assessment and more intensive treatment as clinically indicated.";
  }
  if (risk === "moderate") {
    return "Brief intervention and follow-up; address linked medication-safety risks.";
  }
  return "No substance-specific intervention required from this screen; continue routine care.";
}

/**
 * Compute ASSIST-like specific substance involvement score.
 * Tobacco omits role-failure (Q5) per ASSIST convention.
 */
export function computeAssistStyleSubstanceScore(substanceId, answers = {}) {
  const q2 = Number(answers.frequency ?? 0);
  const q3 = Number(answers.urge ?? 0);
  const q4 = Number(answers.problems ?? 0);
  const q5 = substanceId === "tobacco" ? 0 : Number(answers.roleFailure ?? 0);
  const q6 = Number(answers.othersConcerned ?? 0);
  const q7 = Number(answers.failedControl ?? 0);
  return q2 + q3 + q4 + q5 + q6 + q7;
}

export function buildAssistStyleInterviewSteps(lifetimeUsedIds) {
  const used = ASSIST_STYLE_SUBSTANCES.filter((item) => lifetimeUsedIds.includes(item.id));
  const steps = [{ type: "intro", id: "intro" }, { type: "lifetime", id: "lifetime" }];
  for (const substance of used) {
    steps.push({ type: "frequency", id: `${substance.id}:frequency`, substanceId: substance.id });
    // Skip remaining items when never used in past 3 months — filled at runtime.
    steps.push({ type: "urge", id: `${substance.id}:urge`, substanceId: substance.id });
    steps.push({ type: "problems", id: `${substance.id}:problems`, substanceId: substance.id });
    if (substance.id !== "tobacco") {
      steps.push({ type: "roleFailure", id: `${substance.id}:roleFailure`, substanceId: substance.id });
    }
    steps.push({
      type: "othersConcerned",
      id: `${substance.id}:othersConcerned`,
      substanceId: substance.id,
    });
    steps.push({
      type: "failedControl",
      id: `${substance.id}:failedControl`,
      substanceId: substance.id,
    });
  }
  steps.push({ type: "injection", id: "injection" });
  steps.push({ type: "result", id: "result" });
  return steps;
}

/**
 * After answering frequency=0, skip urge/problems/role/concern/control for that substance.
 */
export function shouldSkipAssistStyleStep(step, answersBySubstance) {
  if (!step?.substanceId) return false;
  if (["urge", "problems", "roleFailure", "othersConcerned", "failedControl"].includes(step.type)) {
    return Number(answersBySubstance?.[step.substanceId]?.frequency ?? 0) === 0;
  }
  return false;
}

export function questionMetaForAssistStyleStep(step) {
  const substance = ASSIST_STYLE_SUBSTANCES.find((item) => item.id === step.substanceId);
  const name = substance?.name || "this substance";
  if (step.type === "frequency") {
    return {
      prompt: `In the past three months, how often has the patient used ${name}?`,
      options: FREQ_OPTIONS,
      responseCard: "frequency",
    };
  }
  if (step.type === "urge") {
    return {
      prompt: `In the past three months, how often has the patient had a strong desire or urge to use ${name}?`,
      options: URGE_OPTIONS,
      responseCard: "frequency",
    };
  }
  if (step.type === "problems") {
    return {
      prompt: (
        `In the past three months, how often has use of ${name} led to health, social, `
        + "legal, or financial problems?"
      ),
      options: PROBLEM_OPTIONS,
      responseCard: "frequency",
    };
  }
  if (step.type === "roleFailure") {
    return {
      prompt: (
        `In the past three months, how often has the patient failed to do what was normally `
        + `expected because of use of ${name}?`
      ),
      options: ROLE_OPTIONS,
      responseCard: "frequency",
    };
  }
  if (step.type === "othersConcerned") {
    return {
      prompt: (
        `Has a friend, relative, or health worker been concerned about the patient's use of ${name}, `
        + "or suggested cutting down?"
      ),
      options: YES_RECENCY_OPTIONS,
      responseCard: "recency",
    };
  }
  if (step.type === "failedControl") {
    return {
      prompt: (
        `Has the patient ever tried and failed to control, cut down, or stop using ${name}?`
      ),
      options: YES_RECENCY_OPTIONS,
      responseCard: "recency",
    };
  }
  return { prompt: "", options: [], responseCard: null };
}

/**
 * Build ASSIST-style feedback report from interview answers.
 */
export function buildAssistStyleClinicianFeedback({
  lifetimeUsedIds = [],
  answersBySubstance = {},
  injection = null,
} = {}) {
  const substances = ASSIST_STYLE_SUBSTANCES
    .filter((item) => lifetimeUsedIds.includes(item.id))
    .map((item) => {
      const answers = answersBySubstance[item.id] || {};
      const score = computeAssistStyleSubstanceScore(item.id, answers);
      const risk = assistStyleRiskFromScore(item.scoreKey, score);
      return {
        id: item.id,
        dimensionId: item.id,
        name: item.name,
        score,
        risk,
        riskLabel: assistRiskLabel(risk),
        rank: risk === "high" ? 0 : risk === "moderate" ? 1 : 2,
        harmIntro: `Regular use of ${item.name.toLowerCase()} can be associated with:`,
        harms: HARM_BY_ID[item.id] || HARM_BY_ID.other,
        intervention: assistStyleIntervention(risk),
      };
    })
    .sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));

  return {
    title: "Clinician feedback report",
    subtitle: "ASSIST-style interviewer results (OpenRX)",
    scoreTableTitle: "Specific substance involvement scores",
    meaningsTitle: "What do these scores mean for intervention?",
    meanings: [
      {
        risk: "low",
        label: "Low",
        text: "Low risk from current pattern of use — no substance-specific intervention from this screen.",
      },
      {
        risk: "moderate",
        label: "Moderate",
        text: "Risk of health and other problems — offer brief intervention and arrange follow-up.",
      },
      {
        risk: "high",
        label: "High",
        text: (
          "Higher risk of serious problems — arrange further assessment and more intensive treatment "
          + "as clinically indicated. This is not a diagnosis."
        ),
      },
    ],
    substances,
    concernPrompt: "Suggested clinical next step",
    nextStep: substances.length
      ? substances
        .map((row) => `${row.name}: ${row.intervention}`)
        .join(" ")
      : "No lifetime substance use reported on this interview.",
    disclaimer: (
      "OpenRX ASSIST-style interviewer aid. Not a WHO ASSIST reprint. "
      + "Results are not a diagnosis and do not replace clinical judgment."
    ),
    resources: [
      { label: "NIDA TAPS Tool", url: "https://nida.nih.gov/taps2" },
      { label: "FindTreatment.gov", url: "https://findtreatment.gov" },
    ],
    injection,
    instrument: "openrx_assist_style_v1",
    completedAt: new Date().toISOString(),
  };
}

export {
  FREQ_OPTIONS,
  URGE_OPTIONS,
  PROBLEM_OPTIONS,
  ROLE_OPTIONS,
  YES_RECENCY_OPTIONS,
};
