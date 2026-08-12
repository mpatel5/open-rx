import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  collectMedicationNames,
  segmentMedicationMentions,
} from "./medicationAnswerTags.js";

describe("medicationAnswerTags", () => {
  it("collects unique medication names preferring longer matches first", () => {
    const names = collectMedicationNames(
      ["metformin", "Metformin ER"],
      [{ name: "lisinopril" }, "metformin"],
    );
    assert.deepEqual(names.map((name) => name.toLowerCase()), [
      "metformin er",
      "lisinopril",
      "metformin",
    ]);
  });

  it("tags medication mentions inside why-prescribed answers", () => {
    const segments = segmentMedicationMentions(
      "Lisinopril is often prescribed for high blood pressure.",
      ["lisinopril"],
    );
    assert.deepEqual(segments, [
      { type: "medication", value: "Lisinopril" },
      { type: "text", value: " is often prescribed for high blood pressure." },
    ]);
  });
});
