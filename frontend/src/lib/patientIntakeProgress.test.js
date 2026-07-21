import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildStructuredIntakePhases,
  computeMedicationQaGateProgress,
  computePatientIntakeProgress,
} from "./patientIntakeProgress.js";

describe("patientIntakeProgress", () => {
  it("builds male structured phases without reproductive; demographics before allergies", () => {
    const phases = buildStructuredIntakePhases({
      gatherStep: "age",
      profile: { sex: "male" },
    });
    assert.deepEqual(
      phases.map((p) => p.id),
      [
        "medications",
        "age",
        "sex",
        "allergies",
        "followups",
        "labs",
        "confirm",
        "reviewing",
      ]
    );
  });

  it("includes reproductive for female profiles between sex and allergies", () => {
    const phases = buildStructuredIntakePhases({
      gatherStep: "allergies",
      profile: { sex: "female" },
    });
    assert.deepEqual(
      phases.map((p) => p.id),
      [
        "medications",
        "age",
        "sex",
        "reproductive",
        "allergies",
        "followups",
        "labs",
        "confirm",
        "reviewing",
      ]
    );
  });

  it("keeps OB care step inside the reproductive About you phase", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "review_all",
      gatherStep: "ob_care",
      profile: { sex: "female", pregnant: true },
    });
    assert.equal(progress.visible, true);
    assert.equal(progress.label, "About you");
    assert.equal(progress.current, 4);
  });

  it("keeps OB care inside About you when breastfeeding", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "review_all",
      gatherStep: "ob_care",
      profile: { sex: "female", breastfeeding: true },
    });
    assert.equal(progress.visible, true);
    assert.equal(progress.label, "About you");
    assert.equal(progress.current, 4);
  });

  it("reports medications as step 1 during intent gathering", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "review_all",
      gatherStep: "intent",
      profile: {},
    });
    assert.equal(progress.visible, true);
    assert.equal(progress.mode, "structured");
    assert.equal(progress.label, "Medications");
    assert.equal(progress.current, 1);
    assert.equal(progress.total, 8);
    assert.equal(progress.percent, 0);
  });

  it("places age before allergies in progress", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "review_all",
      gatherStep: "age",
      profile: {},
    });
    assert.equal(progress.label, "Age");
    assert.equal(progress.current, 2);
    assert.ok(progress.percent < 30);
  });

  it("shows follow-up question detail within the followups phase (before labs)", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "review_all",
      gatherStep: "med_followup",
      profile: { sex: "male" },
      followUpQueue: [
        {
          medication: "ciprofloxacin",
          questions: [{ id: "a" }, { id: "b" }, { id: "c" }],
        },
      ],
      followUpMedIndex: 0,
      followUpQuestionIndex: 1,
    });
    assert.equal(progress.label, "A few more questions");
    assert.equal(progress.detail, "Question 2 of 3");
    assert.equal(progress.current, 5);
    assert.ok(progress.percent >= 40);
    assert.ok(progress.percent < 70);
  });

  it("hides open-ended medication Q&A progress outside gates", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "questions",
      gatherStep: "mq_question",
      mqMedication: "atorvastatin",
      mqQuestion: "What is this for?",
    });
    assert.equal(progress, null);
  });

  it("shows gate progress for medication Q&A MIP steps", () => {
    const progress = computeMedicationQaGateProgress({
      gatherStep: "mq_gate",
      mqMedication: "lisinopril",
      mqQuestion: "Is this safe in pregnancy?",
      mqQuestionId: "pregnancy",
      mqFacts: {},
      mqGate: { id: "about_self" },
    });
    assert.equal(progress.visible, true);
    assert.equal(progress.mode, "medication_qa_gate");
    assert.equal(progress.label, "A few details first");
    assert.equal(progress.current, 1);
    assert.equal(progress.total, 2);
    assert.equal(progress.percent, 0);
  });

  it("advances medication Q&A gate progress after an answer", () => {
    const progress = computeMedicationQaGateProgress({
      gatherStep: "mq_gate",
      mqMedication: "lisinopril",
      mqQuestion: "Is this safe in pregnancy?",
      mqQuestionId: "pregnancy",
      mqFacts: { about_self: true },
      mqGate: { id: "pregnant" },
    });
    assert.equal(progress.current, 2);
    assert.equal(progress.total, 2);
    assert.equal(progress.percent, 50);
  });

  it("tracks short side-effect path phases", () => {
    const med = computePatientIntakeProgress({
      helpIntent: "side_effect",
      gatherStep: "se_medication",
    });
    assert.equal(med.mode, "side_effect");
    assert.equal(med.label, "Medication");
    assert.equal(med.current, 1);
    assert.equal(med.total, 4);

    const symptom = computePatientIntakeProgress({
      helpIntent: "side_effect",
      gatherStep: "se_symptom",
    });
    assert.equal(symptom.label, "What you're noticing");
    assert.equal(symptom.current, 2);

    const answer = computePatientIntakeProgress({
      helpIntent: "side_effect",
      gatherStep: "se_after",
    });
    assert.equal(answer.label, "Answer");
    assert.equal(answer.percent, 100);
  });

  it("tracks short lower-cost path phases", () => {
    const meds = computePatientIntakeProgress({
      helpIntent: "lower_cost",
      gatherStep: "intent",
    });
    assert.equal(meds.mode, "cost");
    assert.equal(meds.label, "Medications");
    assert.equal(meds.current, 1);
    assert.equal(meds.total, 3);

    const details = computePatientIntakeProgress({
      helpIntent: "lower_cost",
      gatherStep: "form_intake",
    });
    assert.equal(details.label, "Form, strength & quantity");
    assert.equal(details.current, 2);

    const reviewing = computePatientIntakeProgress({
      helpIntent: "lower_cost",
      gatherStep: "reviewing",
    });
    assert.equal(reviewing.label, "Looking up costs");
    assert.equal(reviewing.percent, 100);
  });

  it("keeps new_med on structured intake including nm_medication", () => {
    const progress = computePatientIntakeProgress({
      helpIntent: "new_med",
      gatherStep: "nm_medication",
      profile: {},
    });
    assert.equal(progress.mode, "structured");
    assert.equal(progress.label, "Medications");
    assert.equal(progress.current, 1);
  });
});
