import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildTapsNidaResultCard,
  buildTapsNidaResultCards,
  mapOpenRxBandToNidaLevel,
} from "./tapsNidaResultCards.js";

describe("tapsNidaResultCards", () => {
  it("maps OpenRX bands to NIDA taps-summary levels", () => {
    assert.equal(mapOpenRxBandToNidaLevel("Higher Risk"), "high");
    assert.equal(mapOpenRxBandToNidaLevel("Problem Use"), "moderate");
    assert.equal(mapOpenRxBandToNidaLevel("No Use in Past 3 Months"), "low");
  });

  it("uses patient language on the patient audience (no DSM-5 / clinician actions)", () => {
    const card = buildTapsNidaResultCard({
      dimensionId: "marijuana",
      bandLabel: "Higher Risk",
      score: 3,
    }, "patient");
    assert.equal(card.audience, "patient");
    assert.equal(card.riskLevelTitle, "Marijuana: may need a closer look");
    assert.match(card.implications, /not a diagnosis/i);
    assert.match(card.implications, /consult your healthcare provider/i);
    assert.doesNotMatch(card.implications, /DSM-5|Higher Risk|Problem Use/i);
    assert.match(card.suggestedActionIntro, /healthcare professional/i);
    assert.doesNotMatch(card.suggestedActionIntro, /clinical interview/i);
    assert.equal(card.sectionLabels.implications, "What this means");
  });

  it("uses verbatim NIDA clinician language on the clinician audience", () => {
    const card = buildTapsNidaResultCard({
      dimensionId: "marijuana",
      bandLabel: "Higher Risk",
      score: 3,
    }, "clinician");
    assert.equal(card.audience, "clinician");
    assert.equal(
      card.riskLevelTitle,
      "Cannabis Risk Level: High Risk for Cannabis Use Disorder",
    );
    assert.equal(
      card.implications,
      "Patients with this result are at high risk for adverse outcomes related to cannabis use and are likely to meet DSM-5 criteria for a Cannabis Use Disorder.",
    );
    assert.equal(
      card.suggestedActionIntro,
      "The suggested intervention for this group is further assessment, and treatment for those who are found to have a Cannabis Use Disorder.",
    );
    assert.equal(card.suggestedActions[0], "Assess further through a clinical interview.");
    assert.equal(card.sectionLabels.implications, "Implications");
  });

  it("formats clinician stimulant, opioid, tobacco, alcohol, and sedative cards from NIDA", () => {
    const stimulant = buildTapsNidaResultCard({
      dimensionId: "cocaine_meth",
      bandLabel: "Higher Risk",
      score: 2,
    }, "clinician");
    assert.equal(
      stimulant.riskLevelTitle,
      "Stimulant Risk Level: High Risk for Stimulant Use Disorder",
    );

    const opioid = buildTapsNidaResultCard({
      dimensionId: "heroin",
      bandLabel: "Higher Risk",
      score: 2,
    }, "clinician");
    assert.equal(
      opioid.riskLevelTitle,
      "Opioids Risk Level: High Risk for Opioid Use Disorder",
    );
    assert.match(opioid.implications, /highly likely to meet DSM-5/i);

    const other = buildTapsNidaResultCard({
      dimensionId: "other_recreational",
      bandLabel: "Problem Use",
      score: 1,
    }, "clinician");
    assert.equal(
      other.riskLevelTitle,
      "Other Substance Risk Level: Problem Use - Risk for Adverse Outcomes",
    );

    const tobacco = buildTapsNidaResultCard({
      dimensionId: "tobacco",
      bandLabel: "No Use in Past 3 Months",
      score: 0,
    }, "clinician");
    assert.equal(
      tobacco.riskLevelTitle,
      "Tobacco Risk Level: In Early Remission, But at Risk",
    );

    const alcohol = buildTapsNidaResultCard({
      dimensionId: "alcohol",
      bandLabel: "No Use in Past 3 Months",
      score: 0,
    }, "clinician");
    assert.equal(
      alcohol.riskLevelTitle,
      "Alcohol Risk Level: In Early Remission, But at Risk",
    );
    assert.ok(alcohol.additionalResources.some((item) => /NIAAA/i.test(item.label)));

    const sedative = buildTapsNidaResultCard({
      dimensionId: "sedative_rx",
      bandLabel: "No Use in Past 3 Months",
      score: 0,
    }, "clinician");
    assert.equal(
      sedative.riskLevelTitle,
      "Sedative Use Risk Level: Undetermined Risk",
    );
  });

  it("orders patient cards with higher risk before problem use and remission", () => {
    const cards = buildTapsNidaResultCards({
      interpretation: {
        by_dimension: {
          tobacco: { dimension_id: "tobacco", label: "No Use in Past 3 Months", score: 0 },
          marijuana: { dimension_id: "marijuana", label: "Higher Risk", score: 3 },
          other_recreational: {
            dimension_id: "other_recreational",
            label: "Problem Use",
            score: 1,
          },
        },
      },
    }, "patient");
    assert.equal(cards[0].dimensionId, "marijuana");
    assert.equal(cards[1].dimensionId, "other_recreational");
    assert.equal(cards[2].dimensionId, "tobacco");
    assert.equal(cards[0].audience, "patient");
  });
});
