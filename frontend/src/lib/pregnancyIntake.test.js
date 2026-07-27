import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyReproductiveIntakeSkip,
  applyReproductiveIntakeSkipProfile,
  pregnancyIntakeApplicable,
  PREGNANCY_MAX_AGE,
} from "./pregnancyIntake.js";

describe("pregnancyIntake", () => {
  it("matches backend childbearing-age cutoff", () => {
    assert.equal(PREGNANCY_MAX_AGE, 55);
  });

  it("skips intake for males", () => {
    assert.equal(pregnancyIntakeApplicable({ sex: "male", age: 32 }), false);
  });

  it("asks childbearing-age females", () => {
    assert.equal(pregnancyIntakeApplicable({ sex: "female", age: 32 }), true);
    assert.equal(pregnancyIntakeApplicable({ sex: "female", age: 54 }), true);
  });

  it("skips intake for older females", () => {
    assert.equal(pregnancyIntakeApplicable({ sex: "female", age: 55 }), false);
    assert.equal(pregnancyIntakeApplicable({ sex: "female", age: 80 }), false);
  });

  it("asks when female age is not yet known", () => {
    assert.equal(pregnancyIntakeApplicable({ sex: "female" }), true);
  });

  it("marks reproductive intake complete on skip", () => {
    const next = applyReproductiveIntakeSkip({ sex: "female", age: 80 });
    assert.equal(next.reproductiveDone, true);
    assert.equal(next.pregnant, false);
    assert.equal(next.breastfeeding, false);
  });

  it("clears OB care on profile skip", () => {
    const next = applyReproductiveIntakeSkipProfile({
      sex: "female",
      age: 72,
      obCare: "Yes",
    });
    assert.equal(next.pregnant, false);
    assert.equal(next.obCare, null);
  });
});
