import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyMedSuggestion,
  currentMedToken,
  suggestMedications,
} from "./medAutocomplete.js";

describe("medAutocomplete", () => {
  it("suggests lisinopril for lisopril", () => {
    const suggestions = suggestMedications("lisopril");
    assert.ok(suggestions.includes("lisinopril"));
  });

  it("suggests methotrexate for mehotrate", () => {
    const suggestions = suggestMedications("mehotrate");
    assert.ok(suggestions.includes("methotrexate"));
  });

  it("uses the current line for multi-line lists", () => {
    assert.equal(currentMedToken("metformin\nliso"), "liso");
    assert.equal(applyMedSuggestion("metformin\nliso", "lisinopril"), "metformin\nlisinopril");
  });

  it("suggests for a single letter", () => {
    const suggestions = suggestMedications("m", { limit: 600 });
    assert.ok(suggestions.length > 0);
    assert.ok(suggestions.every((name) => name.startsWith("m")));
  });
});
