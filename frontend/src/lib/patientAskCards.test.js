import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildAskCards,
  formatMonthlyCost,
  medicationPricesForDisplay,
} from "./patientAskCards.js";

describe("medicationPricesForDisplay", () => {
  it("lists every medicine including unavailable prices", () => {
    const prices = medicationPricesForDisplay({
      summary: {
        cost: {
          medication_prices: [
            { medication: "atorvastatin", estimated_monthly_cost: 11.5, has_price: true },
            { medication: "specialty-cream", estimated_monthly_cost: null, has_price: false },
          ],
        },
      },
    });
    assert.equal(prices.length, 2);
    assert.equal(prices[0].medication, "atorvastatin");
    assert.equal(prices[0].has_price, true);
    assert.equal(prices[1].medication, "specialty-cream");
    assert.equal(prices[1].has_price, false);
  });

  it("falls back to patient_report prices", () => {
    const prices = medicationPricesForDisplay({
      summary: { cost: { medication_prices: [] } },
      result: {
        patient_report: {
          medication_prices: [
            { medication: "metformin", estimated_monthly_cost: 12.5 },
          ],
        },
      },
    });
    assert.equal(prices.length, 1);
    assert.equal(formatMonthlyCost(prices[0].estimated_monthly_cost), "$12.50");
  });
});

describe("buildAskCards", () => {
  it("builds medication-specific cards from findings and regimen", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 32, sex: "female", pregnant: true },
        medications: [
          { generic_name: "methotrexate", disposition: "Continue" },
          { generic_name: "ibuprofen", disposition: "Stop" },
          { generic_name: "warfarin", disposition: "Continue" },
        ],
        actions: [
          {
            id: "1",
            priority: "High",
            medication: "methotrexate",
            category: "pregnancy",
            action: "Review methotrexate in pregnancy",
            reason: "Contraindicated in pregnancy",
          },
          {
            id: "2",
            priority: "High",
            medication: "Ibuprofen + Warfarin",
            category: "interaction",
            action: "Review interaction",
          },
        ],
        cost: {
          estimated_monthly_regimen_cost: 35,
          medication_prices: [
            { medication: "methotrexate", estimated_monthly_cost: 12.95 },
            { medication: "ibuprofen", estimated_monthly_cost: 10.88 },
          ],
        },
        patient_messages: {
          questions_for_your_doctor: ["Is ibuprofen safe with my blood thinner?"],
        },
        data_quality: { missing: [{ label: "Creatinine", domain: "Labs" }] },
      },
      result: { patient_report: {} },
    });

    assert.ok(cards.includes("Is ibuprofen safe with my blood thinner?"));
    assert.ok(cards.some((q) => /methotrexate/i.test(q) && /pregnan/i.test(q)));
    assert.ok(cards.some((q) => /ibuprofen/i.test(q)));
    assert.ok(cards.some((q) => /cost/i.test(q)));
    assert.equal(cards[0].toLowerCase().includes("cost"), true);
    assert.ok(cards.every((q) => !/^are any of my medicines risky together\?$/i.test(q)));
    assert.ok(cards.length <= 6);
  });

  it("always includes a cost follow-up when prices exist", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 40 },
        medications: [
          { generic_name: "atorvastatin", disposition: "Continue" },
          { generic_name: "lisinopril", disposition: "Continue" },
        ],
        actions: [
          { id: "1", priority: "High", medication: "atorvastatin", category: "hepatic", action: "Monitor liver" },
          { id: "2", priority: "High", medication: "lisinopril", category: "renal", action: "Review kidney dosing" },
        ],
        cost: {
          estimated_monthly_regimen_cost: 22,
          medication_prices: [
            { medication: "atorvastatin", estimated_monthly_cost: 11.5 },
            { medication: "lisinopril", estimated_monthly_cost: 10.5 },
          ],
        },
        patient_messages: {
          questions_for_your_doctor: [
            "Are all of my medicines still necessary?",
            "Should any doses be lower because of my kidneys or liver?",
            "Is there a safer or simpler option for any of my medicines?",
            "What should I ask my doctor about Atorvastatin?",
            "Does my kidney function change how I should take Lisinopril?",
          ],
        },
        data_quality: { missing: [] },
      },
    });
    assert.ok(cards.some((q) => /cost/i.test(q)));
  });

  it("names medicines in fallbacks when there are no findings", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 40, sex: "male" },
        medications: [
          { generic_name: "metformin", disposition: "Continue" },
          { generic_name: "lisinopril", disposition: "Continue" },
        ],
        actions: [],
        cost: { medication_prices: [] },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    });
    assert.ok(cards.some((q) => /metformin/i.test(q)));
    assert.ok(cards.some((q) => /lisinopril/i.test(q) || /metformin/i.test(q)));
  });
});
