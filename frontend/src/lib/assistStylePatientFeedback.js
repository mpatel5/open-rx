/**
 * ASSIST-inspired patient feedback report layout for TAPS results.
 * Keeps TAPS scoring/bands; uses Low / Moderate / High presentation.
 * Harm lists are original OpenRX wording (layout inspired by WHO ASSIST
 * feedback cards — not a verbatim copy of copyrighted WHO text).
 */

import {
  mapOpenRxBandToNidaLevel,
} from "./tapsNidaResultCards.js";
import { tapsDimensionDisplayName } from "./substanceScreening.js";

const RISK_MEANINGS = {
  low: "You are at low risk of health and other problems from your current pattern of use.",
  moderate: "You are at risk of health and other problems from your current pattern of substance use.",
  high: (
    "You are at higher risk of serious problems (health, social, financial, legal, or relationship) "
    + "from your current pattern of use. Please talk with your healthcare provider — "
    + "this screening is not a diagnosis."
  ),
};

const RISK_RANK = { high: 0, moderate: 1, low: 2 };

/** Original educational harm lists keyed by TAPS dimension id. */
const HARM_CATALOG = {
  tobacco: {
    intro: "Regular tobacco use can be associated with:",
    harms: [
      "Breathing problems, asthma flare-ups, and chronic lung disease",
      "Heart disease, stroke, and high blood pressure",
      "Cancers of the lung and other organs",
      "Faster skin aging and dental problems",
      "Pregnancy risks, including low birth weight",
      "Secondhand smoke risks for children and others nearby",
    ],
  },
  alcohol: {
    intro: "Regular heavy alcohol use can be associated with:",
    harms: [
      "Injuries, accidents, and impaired judgment",
      "Liver disease, pancreatitis, and digestive problems",
      "Mood changes, anxiety, depression, and sleep problems",
      "Memory and concentration difficulties",
      "High blood pressure, heart disease, and stroke",
      "Relationship, work, and financial strain",
      "Pregnancy risks and fetal harm",
    ],
  },
  marijuana: {
    intro: "Regular cannabis use can be associated with:",
    harms: [
      "Problems with attention, memory, and motivation",
      "Anxiety, panic, or low mood in some people",
      "Breathing irritation with smoked products",
      "Higher risk of psychosis for people with personal or family history",
      "Impaired driving and accident risk",
    ],
  },
  cocaine_meth: {
    intro: "Regular stimulant use (cocaine, crack, or methamphetamine) can be associated with:",
    harms: [
      "Trouble sleeping, reduced appetite, and weight loss",
      "Rapid heartbeat, high blood pressure, and chest pain",
      "Anxiety, agitation, paranoia, or mood swings",
      "Aggressive behavior and intense craving",
      "Heart problems and, rarely, sudden death",
      "Risk of psychosis with heavy or repeated use",
    ],
  },
  stimulant_rx: {
    intro: "Non-medical use of ADHD or stimulant medications can be associated with:",
    harms: [
      "Trouble sleeping, reduced appetite, and weight loss",
      "Rapid heartbeat, high blood pressure, and anxiety",
      "Mood swings, irritability, or paranoia",
      "Dependence risk when used other than prescribed",
      "Dangerous interactions with other medicines or alcohol",
    ],
  },
  heroin: {
    intro: "Regular opioid use (including heroin) can be associated with:",
    harms: [
      "Drowsiness, nausea, constipation, and itching",
      "Trouble concentrating and remembering",
      "Tolerance, withdrawal, and strong craving",
      "Overdose risk, especially with alcohol or sedatives",
      "Relationship, work, and legal problems",
      "Injection-related infection risk when injected",
    ],
  },
  opioid_rx: {
    intro: "Non-medical use of prescription opioid pain relievers can be associated with:",
    harms: [
      "Drowsiness, nausea, constipation, and slowed breathing",
      "Tolerance, withdrawal, and craving",
      "Overdose risk, especially combined with alcohol or sedatives",
      "Falls, accidents, and impaired driving",
      "Relationship, work, and daily-function problems",
    ],
  },
  sedative_rx: {
    intro: "Non-medical use of anxiety or sleep medications can be associated with:",
    harms: [
      "Drowsiness, dizziness, and confusion",
      "Trouble concentrating and remembering",
      "Falls and accident risk",
      "Tolerance and withdrawal after regular use",
      "Dangerous overdose risk with alcohol or opioids",
      "Worsening anxiety or sleep problems over time",
    ],
  },
  other_recreational: {
    intro: "Other recreational substance use can be associated with:",
    harms: [
      "Unpredictable effects depending on the substance",
      "Accidents, impaired judgment, and injury",
      "Mood, sleep, and mental-health changes",
      "Interactions with prescribed medicines",
      "Legal, relationship, or work problems",
    ],
  },
};

const DEFAULT_HARMS = {
  intro: "Substance use can be associated with:",
  harms: [
    "Health problems that vary by substance and pattern of use",
    "Mood, sleep, and concentration changes",
    "Accident and injury risk",
    "Strain on relationships, work, or finances",
  ],
};

function sourceRowsFromResult(resultOrPresentation) {
  const rows = resultOrPresentation?.allDimensionRows
    || resultOrPresentation?.dimensionRows
    || [];
  if (rows.length) return rows;
  const fromInterpretation = resultOrPresentation?.interpretation?.by_dimension;
  return Object.values(fromInterpretation || {}).map((row) => ({
    dimensionId: row.dimension_id || row.dimension,
    bandLabel: row.label || row.band_id,
    score: row.score,
  }));
}

/**
 * Map TAPS band → ASSIST-style Low / Moderate / High for patient feedback.
 * @param {string} bandLabel
 * @returns {"low"|"moderate"|"high"}
 */
export function mapTapsBandToAssistRisk(bandLabel) {
  const level = mapOpenRxBandToNidaLevel(bandLabel);
  if (level === "high") return "high";
  if (level === "moderate") return "moderate";
  return "low";
}

export function assistRiskLabel(risk) {
  if (risk === "high") return "High";
  if (risk === "moderate") return "Moderate";
  return "Low";
}

function harmProfileForDimension(dimensionId) {
  return HARM_CATALOG[String(dimensionId || "")] || DEFAULT_HARMS;
}

/**
 * Build ASSIST-style patient feedback report from a TAPS result/presentation.
 * @param {object} resultOrPresentation
 */
export function buildAssistStylePatientFeedback(resultOrPresentation) {
  const substances = sourceRowsFromResult(resultOrPresentation)
    .map((row) => {
      const dimensionId = String(row?.dimensionId || row?.dimension_id || "");
      if (!dimensionId) return null;
      const risk = mapTapsBandToAssistRisk(row?.bandLabel || row?.label || "");
      const harm = harmProfileForDimension(dimensionId);
      const score = row?.score;
      return {
        id: dimensionId,
        dimensionId,
        name: tapsDimensionDisplayName(dimensionId, row),
        score: score == null || score === "" ? null : Number(score),
        risk,
        riskLabel: assistRiskLabel(risk),
        rank: RISK_RANK[risk] ?? 9,
        harmIntro: harm.intro,
        harms: harm.harms,
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));

  return {
    title: "Your feedback report",
    subtitle: "Based on your Medication Abuse Alert (TAPS) answers",
    scoreTableTitle: "Substance involvement summary",
    meaningsTitle: "What do your scores mean?",
    meanings: [
      { risk: "low", label: "Low", text: RISK_MEANINGS.low },
      { risk: "moderate", label: "Moderate", text: RISK_MEANINGS.moderate },
      { risk: "high", label: "High", text: RISK_MEANINGS.high },
    ],
    substances,
    concernPrompt: "Are you concerned about your substance use?",
    nextStep: (
      "If yes — or if anything here raises questions — bring this report to your "
      + "healthcare provider. They can help you understand what it means for your care."
    ),
    disclaimer: (
      "This screening is not a diagnosis and does not replace advice from your healthcare professional. "
      + "Results use TAPS scoring with a patient-friendly feedback layout."
    ),
    resources: [
      { label: "NIDA TAPS Tool", url: "https://nida.nih.gov/taps2" },
      { label: "FindTreatment.gov", url: "https://findtreatment.gov" },
    ],
  };
}
