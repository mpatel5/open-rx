/**
 * NIDA TAPS Tool result cards for View Report.
 * Clinician: verbatim copy from https://nida.nih.gov/api/taps-summary
 * Patient: governed plain language (categories + discuss with clinician; no DSM-5 / clinician actions)
 */

import { nidaTapsSummaryEntry } from "./nidaTapsSummaryCatalog.js";
import { tapsDimensionDisplayName } from "./substanceScreening.js";

const PATIENT_NEXT_STEP =
  "Discuss these results with your healthcare professional if you have questions.";
const PATIENT_DISCLAIMER =
  "This screening is not a diagnosis and does not replace advice from your healthcare professional.";
const PATIENT_RESOURCES = [
  {
    label: "NIDA TAPS Tool",
    url: "https://nida.nih.gov/taps2",
  },
  {
    label: "FindTreatment.gov",
    url: "https://findtreatment.gov",
  },
];

/**
 * Map OpenRX TAPS band labels to NIDA taps-summary riskLevel keys.
 * OpenRX: Higher Risk / Problem Use / No Use in Past 3 Months
 * NIDA API: High / Moderate / Low / Minimal
 */
export function mapOpenRxBandToNidaLevel(bandLabel) {
  const text = String(bandLabel || "").toLowerCase();
  if (text.includes("higher") || text.includes("high risk") || text === "high") {
    return "high";
  }
  if (text.includes("problem") || text === "moderate") {
    return "moderate";
  }
  if (text.includes("minimal")) {
    return "minimal";
  }
  if (
    text.includes("no use")
    || text.includes("no_use")
    || text.includes("undetermined")
    || text.includes("remission")
    || text === "low"
  ) {
    return "low";
  }
  return null;
}

function normalizeAudience(audience) {
  return String(audience || "patient").toLowerCase() === "clinician"
    ? "clinician"
    : "patient";
}

function openRxBandKey(bandLabel) {
  const text = String(bandLabel || "").toLowerCase();
  if (text.includes("higher") || text.includes("high risk")) return "higher_risk";
  if (text.includes("problem")) return "problem_use";
  if (text.includes("no use") || text.includes("no_use") || text.includes("remission")) {
    return "no_use";
  }
  return "other";
}

function openRxBandRank(bandKey) {
  if (bandKey === "higher_risk") return 0;
  if (bandKey === "problem_use") return 1;
  if (bandKey === "no_use") return 3;
  return 2;
}

function nidaLevelRank(level) {
  if (level === "high") return 0;
  if (level === "moderate") return 1;
  if (level === "low") return 2;
  if (level === "minimal") return 3;
  return 4;
}

function patientBandTitle(bandKey, substance) {
  if (bandKey === "higher_risk") return `${substance}: may need a closer look`;
  if (bandKey === "problem_use") return `${substance}: worth discussing`;
  if (bandKey === "no_use") return `${substance}: no recent use flagged`;
  return `${substance}: screening result`;
}

function buildPatientResultCard(row) {
  const dimensionId = String(row?.dimensionId || row?.dimension_id || "");
  const bandLabel = row?.bandLabel || row?.label || "";
  const bandKey = openRxBandKey(bandLabel);
  const substance = tapsDimensionDisplayName(dimensionId, row);

  let implications;
  if (bandKey === "higher_risk") {
    implications = (
      `Your answers about ${substance.toLowerCase()} suggest this may be important for your overall care. `
      + "Please consult your healthcare provider to discuss your responses. "
      + "This screening is not a diagnosis."
    );
  } else if (bandKey === "problem_use") {
    implications = (
      `Your answers about ${substance.toLowerCase()} show some recent use that can matter for your health. `
      + "Please consult your healthcare provider to discuss your responses. "
      + "This screening is not a diagnosis."
    );
  } else {
    implications = (
      `Your answers did not flag recent ${substance.toLowerCase()} use on this screening. `
      + "You can still talk with your healthcare provider if you have questions. "
      + "This screening is not a diagnosis."
    );
  }

  return {
    id: `${dimensionId}-${bandKey}-patient`,
    audience: "patient",
    dimensionId,
    band: bandKey,
    rank: openRxBandRank(bandKey),
    score: row?.score,
    riskLevelTitle: patientBandTitle(bandKey, substance),
    implications,
    suggestedActionIntro: PATIENT_NEXT_STEP,
    suggestedActions: [
      "Bring this report to your visit if you want help reviewing it together.",
    ],
    additionalResources: PATIENT_RESOURCES,
    sectionLabels: {
      implications: "What this means",
      suggestedAction: "What you can do next",
      additionalResources: "Helpful links",
    },
    disclaimer: PATIENT_DISCLAIMER,
  };
}

function buildClinicianResultCard(row) {
  const dimensionId = String(row?.dimensionId || row?.dimension_id || "");
  const bandLabel = row?.bandLabel || row?.label || "";
  const nidaLevel = mapOpenRxBandToNidaLevel(bandLabel);
  const entry = nidaTapsSummaryEntry(dimensionId, nidaLevel);
  if (!entry) return null;

  return {
    id: `${dimensionId}-${nidaLevel}-clinician`,
    audience: "clinician",
    dimensionId,
    band: nidaLevel,
    nidaRiskLevel: entry.nidaRiskLevel,
    rank: nidaLevelRank(nidaLevel),
    score: row?.score,
    riskLevelTitle: entry.displayTitle,
    implications: entry.description,
    suggestedActionIntro: entry.suggestedActionIntro,
    suggestedActions: entry.suggestedActions,
    additionalResources: entry.additionalResources,
    sectionLabels: {
      implications: "Implications",
      suggestedAction: "Suggested Action",
      additionalResources: "Additional Resources",
    },
    disclaimer:
      "The following implications, results and suggested actions are intended to serve as a reference guide for practitioners. They DO NOT REPLACE clinical judgement.",
  };
}

/**
 * Build one audience-specific TAPS result card.
 * @param {object} row
 * @param {"patient"|"clinician"} [audience="patient"]
 */
export function buildTapsNidaResultCard(row, audience = "patient") {
  const resolved = normalizeAudience(audience);
  return resolved === "clinician"
    ? buildClinicianResultCard(row)
    : buildPatientResultCard(row);
}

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
 * Build ordered audience-specific cards from a completed screening presentation/result.
 * @param {object} resultOrPresentation
 * @param {"patient"|"clinician"} [audience="patient"]
 */
export function buildTapsNidaResultCards(resultOrPresentation, audience = "patient") {
  const resolved = normalizeAudience(audience);
  return sourceRowsFromResult(resultOrPresentation)
    .map((row) => buildTapsNidaResultCard(row, resolved))
    .filter(Boolean)
    .sort((a, b) => a.rank - b.rank || a.riskLevelTitle.localeCompare(b.riskLevelTitle));
}
