/**
 * Clinician-facing TAPS report model (NIDA taps-summary cards + score table).
 */

import {
  buildTapsNidaResultCards,
  mapOpenRxBandToNidaLevel,
} from "./tapsNidaResultCards.js";
import { tapsDimensionDisplayName } from "./substanceScreening.js";

const RISK_LABEL = {
  high: "High",
  moderate: "Moderate",
  low: "Low",
  minimal: "Minimal",
};

const RISK_RANK = { high: 0, moderate: 1, low: 2, minimal: 3 };

function sourceRows(entry) {
  const fromCards = buildTapsNidaResultCards(entry, "clinician");
  if (fromCards.length) {
    return fromCards.map((card) => {
      const riskKey = String(card.band || mapOpenRxBandToNidaLevel(card.nidaRiskLevel) || "low").toLowerCase();
      return {
        id: card.dimensionId,
        name: tapsDimensionDisplayName(card.dimensionId),
        score: card.score,
        risk: riskKey,
        riskLabel: card.nidaRiskLevel || RISK_LABEL[riskKey] || riskKey,
        rank: card.rank ?? 9,
        card,
      };
    });
  }

  const rows = entry?.dimension_results || [];
  return rows.map((row) => {
    const dimensionId = row.dimension_id || row.dimensionId;
    const bandLabel = row.nida_category || row.label || row.status || "";
    const risk = mapOpenRxBandToNidaLevel(bandLabel) || "low";
    return {
      id: dimensionId,
      name: tapsDimensionDisplayName(dimensionId, row),
      score: row.score,
      risk,
      riskLabel: RISK_LABEL[risk] || bandLabel || "—",
      rank: RISK_RANK[risk] ?? 9,
      card: null,
    };
  }).sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
}

/**
 * Build a printable clinician TAPS report from a screening result entry.
 * @param {object} entry
 */
export function buildTapsClinicianReport(entry) {
  const substances = sourceRows(entry);
  const cards = substances.map((row) => row.card).filter(Boolean);

  return {
    title: "TAPS clinician report",
    subtitle: "NIDA TAPS Tool · clinician summary",
    completedAt: entry?.completed_at || null,
    instrumentVersion: entry?.instrument_version || null,
    status: entry?.status || "completed",
    scoreTableTitle: "Substance-specific results",
    substances,
    cards,
    diagnosis: entry?.diagnosis || entry?.clinical_diagnosis || "Not assessed by TAPS",
    disclaimer:
      entry?.disclaimer
      || "The following implications, results and suggested actions are intended to serve as a reference guide for practitioners. They DO NOT REPLACE clinical judgement.",
    attribution:
      entry?.attribution_label
      || "Source: National Institute on Drug Abuse (NIDA) TAPS Tool",
    resources: [
      { label: "NIDA TAPS Tool", url: "https://nida.nih.gov/taps2" },
      { label: "FindTreatment.gov", url: "https://findtreatment.gov" },
    ],
  };
}
