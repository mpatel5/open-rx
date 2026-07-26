import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  ASK_OWN_QUESTION,
  MEDICATION_QUESTION_TOPICS,
  choicesForMedicationQuestionMenu,
  classifyMedicationQuestion,
  extractOtherMedicationFromQuestion,
  medicationQuestionAsk,
  questionTextForSuggestion,
  requiredGatesForMedicationQuestion,
  resolveMedicationQuestionId,
  isReviewMetaFollowUpQuestion,
} from "./medicationQuestion.js";

describe("medicationQuestion navigation", () => {
  it("shows five topics plus ask-your-own on the main screen", () => {
    const choices = choicesForMedicationQuestionMenu("topics");
    assert.equal(MEDICATION_QUESTION_TOPICS.length, 5);
    assert.equal(choices.length, 6);
    assert.equal(choices[choices.length - 1].id, ASK_OWN_QUESTION.id);
    assert.ok(choices.every((item) => item.id === "other" || item.description));
  });

  it("shows topic children plus ask-your-own on submenu screens", () => {
    const choices = choicesForMedicationQuestionMenu("how_to_take");
    assert.ok(choices.length > 1);
    assert.equal(choices[choices.length - 1].id, "other");
    assert.ok(choices.some((item) => item.id === "with_food"));
  });

  it("builds medication-specific ask prompt", () => {
    assert.equal(medicationQuestionAsk("warfarin"), "How can I help you with warfarin?");
  });

  it("builds question text for chip labels that are not full questions", () => {
    const text = questionTextForSuggestion(
      { id: "side_effects", label: "Side effects", category: "side_effect" },
      "isotretinoin"
    );
    assert.match(text, /side effects/i);
    assert.match(text, /isotretinoin/i);
  });

  it("resolves storage question id from free-text wording", () => {
    assert.equal(
      resolveMedicationQuestionId("Where should I keep Medrol?"),
      "storage"
    );
    assert.equal(
      resolveMedicationQuestionId(
        "What should I know about storage instructions while taking Medrol?",
        "storage"
      ),
      "storage"
    );
  });

  it("resolves missed-dose topics from natural wording", () => {
    assert.equal(
      resolveMedicationQuestionId("I forgot to take my lisinopril today"),
      "forgot_today"
    );
    assert.equal(
      resolveMedicationQuestionId("What should I do if I miss a dose?"),
      "missed_dose"
    );
    assert.equal(resolveMedicationQuestionId("forgot dose"), "missed_dose");
  });

  it("uses explicit missed-dose question text for chip topics", () => {
    const missed = questionTextForSuggestion(
      { id: "missed_dose", label: "Missed dose", category: "administration", questionText: "What should I do if I miss a dose?" },
      "lisinopril"
    );
    assert.equal(missed, "What should I do if I miss a dose?");

    const forgot = questionTextForSuggestion(
      {
        id: "forgot_today",
        label: "Forgot today's dose",
        category: "administration",
        questionText: "I forgot to take my dose today. What should I do?",
      },
      "lisinopril"
    );
    assert.match(forgot, /forgot to take my dose today/i);
  });

  it("flags review-meta follow-ups that should not use single-med Q&A", () => {
    assert.equal(
      isReviewMetaFollowUpQuestion("Are all of my medicines, including Medrol, still necessary?"),
      true
    );
    assert.equal(
      isReviewMetaFollowUpQuestion("What should I know about side effects while taking Medrol?"),
      false
    );
  });
});

describe("medicationQuestion minimum information", () => {
  it("asks nothing for indication questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "metformin",
      questionText: "What does it treat?",
      questionId: "what_treats",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(classifyMedicationQuestion("What does it treat?", "what_treats"), "indication");
  });

  it("asks nothing for with-food questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "metformin",
      questionText: "With or without food?",
      questionId: "with_food",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(classifyMedicationQuestion("With or without food?", "with_food"), "administration");
  });

  it("asks only the other medicine for interaction questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "lisinopril",
      questionText: "Can I take this with another medicine?",
      questionId: "with_rx",
      facts: {},
    });
    assert.equal(gates.length, 1);
    assert.equal(gates[0].id, "other_medication");
    assert.equal(gates[0].freeText, true);
    assert.match(gates[0].placeholder || "", /search|pick/i);
  });

  it("skips other-medicine gate when ibuprofen is already in the question", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "lisinopril",
      questionText: "Can I take this with ibuprofen?",
      questionId: "with_ibuprofen",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(extractOtherMedicationFromQuestion("Can I take this with ibuprofen?", "lisinopril"), "ibuprofen");
  });

  it("asks pregnancy-relevant gates only for pregnancy questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "methotrexate",
      questionText: "What should I know about pregnancy while taking methotrexate?",
      questionId: "pregnancy",
      facts: {},
    });
    const ids = gates.map((g) => g.id);
    assert.deepEqual(ids, ["about_self", "pregnant"]);
    assert.ok(!ids.includes("currently_taking"));
    assert.ok(!ids.includes("allergies"));
    assert.ok(!ids.includes("age"));
  });

  it("treats pregnancy unsure as answered so it does not re-ask", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "methotrexate",
      questionText: "What should I know about pregnancy while taking methotrexate?",
      questionId: "pregnancy",
      facts: { about_self: true, pregnant: null },
    });
    assert.equal(gates.length, 0);
  });

  it("does not ask adherence or symptom timeline for educational side-effect questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "isotretinoin",
      questionText: "What should I know about side effects while taking isotretinoin?",
      questionId: "side_effects",
      facts: {},
    });
    assert.equal(gates.length, 0);
  });

  it("classifies experiencing_side_effect without MIP gates", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "lisinopril",
      questionText:
        "I'm experiencing dizziness while taking lisinopril. "
        + "According to the medication label, is this a known side effect?",
      questionId: "experiencing_side_effect",
      facts: {},
    });
    assert.equal(gates.length, 0);
  });

  it("does not collect labs or indication for monitoring questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "methotrexate",
      questionText: "What blood work do I need?",
      questionId: "labs_needed",
      facts: {},
    });
    assert.equal(gates.length, 0);
    const ids = gates.map((g) => g.id);
    assert.ok(!ids.includes("has_labs"));
    assert.ok(!ids.includes("lab_notes"));
    assert.ok(!ids.includes("indication"));
  });
});
