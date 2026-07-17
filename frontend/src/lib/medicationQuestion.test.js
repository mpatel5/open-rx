import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  classifyMedicationQuestion,
  extractOtherMedicationFromQuestion,
  requiredGatesForMedicationQuestion,
} from "./medicationQuestion.js";

describe("medicationQuestion minimum information", () => {
  it("asks nothing for indication questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "metformin",
      questionText: "What's it for?",
      questionId: "indication",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(classifyMedicationQuestion("What's it for?", "indication"), "indication");
  });

  it("asks nothing for with-food questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "metformin",
      questionText: "Should I take this with food?",
      questionId: "with_food",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(classifyMedicationQuestion("Should I take this with food?"), "administration");
  });

  it("asks only the other medicine for interaction questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "lisinopril",
      questionText: "Can I take this with another medicine?",
      questionId: "with_other",
      facts: {},
    });
    assert.equal(gates.length, 1);
    assert.equal(gates[0].id, "other_medication");
  });

  it("skips other-medicine gate when ibuprofen is already in the question", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "lisinopril",
      questionText: "Can I take this with ibuprofen?",
      facts: {},
    });
    assert.equal(gates.length, 0);
    assert.equal(extractOtherMedicationFromQuestion("Can I take this with ibuprofen?", "lisinopril"), "ibuprofen");
  });

  it("asks pregnancy-relevant gates only for pregnancy questions", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "methotrexate",
      questionText: "Is this safe during pregnancy?",
      questionId: "pregnancy",
      facts: {},
    });
    const ids = gates.map((g) => g.id);
    assert.deepEqual(ids, ["about_self", "pregnant", "currently_taking"]);
    assert.ok(!ids.includes("allergies"));
    assert.ok(!ids.includes("age"));
  });

  it("treats pregnancy unsure as answered so it does not re-ask", () => {
    const gates = requiredGatesForMedicationQuestion({
      medication: "methotrexate",
      questionText: "Is this safe during pregnancy?",
      questionId: "pregnancy",
      facts: { about_self: true, pregnant: null, currently_taking: true },
    });
    assert.equal(gates.length, 0);
  });
});
