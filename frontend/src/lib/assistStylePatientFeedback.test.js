import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import {
  buildAssistStylePatientFeedback,
  mapTapsBandToAssistRisk,
} from "./assistStylePatientFeedback.js";

describe("assistStylePatientFeedback", () => {
  it("maps TAPS bands to ASSIST-style Low / Moderate / High", () => {
    assert.equal(mapTapsBandToAssistRisk("Higher Risk"), "high");
    assert.equal(mapTapsBandToAssistRisk("Problem Use"), "moderate");
    assert.equal(mapTapsBandToAssistRisk("No Use in Past 3 Months"), "low");
  });

  it("builds a patient feedback report with score table rows and harm cards", () => {
    const report = buildAssistStylePatientFeedback({
      interpretation: {
        by_dimension: {
          tobacco: { dimension_id: "tobacco", label: "No Use in Past 3 Months", score: 0 },
          marijuana: { dimension_id: "marijuana", label: "Higher Risk", score: 3 },
          alcohol: { dimension_id: "alcohol", label: "Problem Use", score: 1 },
        },
      },
    });

    assert.equal(report.title, "Your feedback report");
    assert.equal(report.substances.length, 3);
    assert.equal(report.substances[0].dimensionId, "marijuana");
    assert.equal(report.substances[0].risk, "high");
    assert.equal(report.substances[0].riskLabel, "High");
    assert.equal(report.substances[1].dimensionId, "alcohol");
    assert.equal(report.substances[1].risk, "moderate");
    assert.equal(report.substances[2].dimensionId, "tobacco");
    assert.equal(report.substances[2].risk, "low");
    assert.ok(report.substances[0].harms.length >= 3);
    assert.match(report.meanings[2].text, /not a diagnosis/i);
    assert.doesNotMatch(report.meanings.map((m) => m.text).join(" "), /DSM-5|likely to be dependent/i);
    assert.match(report.concernPrompt, /concerned/i);
  });

  it("uses original harm wording for prescription opioids and sedatives", () => {
    const report = buildAssistStylePatientFeedback({
      dimensionRows: [
        { dimensionId: "opioid_rx", bandLabel: "Higher Risk", score: 2 },
        { dimensionId: "sedative_rx", bandLabel: "Problem Use", score: 1 },
      ],
    });
    const opioid = report.substances.find((row) => row.dimensionId === "opioid_rx");
    const sedative = report.substances.find((row) => row.dimensionId === "sedative_rx");
    assert.match(opioid.harmIntro, /prescription opioid/i);
    assert.match(sedative.harmIntro, /anxiety or sleep/i);
    assert.ok(opioid.harms.some((item) => /overdose/i.test(item)));
    assert.ok(sedative.harms.some((item) => /alcohol or opioids/i.test(item)));
  });

  it("wires ASSIST-style feedback into the patient Medication Abuse Alert result view", () => {
    const source = readFileSync(
      new URL("../components/substance/MedicationAbuseAlertModal.jsx", import.meta.url),
      "utf8",
    );
    assert.match(source, /AssistStyleFeedbackReport/);
    assert.match(source, /buildAssistStylePatientFeedback/);
    assert.match(source, /audience !== "clinician"/);
    assert.match(source, /Print this report/);
    assert.match(source, /Send to your doctor/);
    assert.match(source, /Create an account to send to your doctor/);
    assert.match(source, /Guests can print this report/);
    assert.match(source, /printFeedbackReport/);
    assert.match(source, /PatientClinicianShare/);
    assert.match(source, /isGuest/);
  });
});
