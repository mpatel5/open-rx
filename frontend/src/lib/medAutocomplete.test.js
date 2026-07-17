import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyMedSuggestion,
  currentMedToken,
  filterMedicationsByPrefix,
  isMedicationPrefix,
  suggestMedications,
} from "./medAutocomplete.js";

describe("medAutocomplete", () => {
  it("filters methotrexate by prefix", () => {
    const suggestions = suggestMedications("met", { limit: 24 });
    assert.ok(suggestions.includes("methotrexate"));
    assert.ok(suggestions.every((name) => name.startsWith("met")));
  });

  it("rejects typed prefixes that are not on the list", () => {
    assert.equal(isMedicationPrefix("mehotrate"), false);
    assert.equal(isMedicationPrefix("met"), true);
    assert.deepEqual(filterMedicationsByPrefix("mehotrate"), []);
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

  it("filters out food allergen names from extraNames", () => {
    const foods = ["peanut", "fish", "egg", "milk", "codfish", "walnut"];
    const suggestions = filterMedicationsByPrefix("pe", {
      limit: 24,
      extraNames: [...foods, "penicillin", "pepto"],
    });
    assert.ok(suggestions.includes("penicillin") || suggestions.some((n) => n.startsWith("pe")));
    assert.ok(!suggestions.includes("peanut"));
    assert.deepEqual(
      filterMedicationsByPrefix("fish", { extraNames: foods }),
      []
    );
    assert.deepEqual(
      filterMedicationsByPrefix("egg", { extraNames: foods }),
      []
    );
  });

  it("still suggests vitamins and minerals when provided as extras", () => {
    const suggestions = filterMedicationsByPrefix("vit", {
      extraNames: ["vitamin d", "vitamin b12", "calcium"],
    });
    assert.ok(suggestions.includes("vitamin d"));
    assert.ok(suggestions.includes("vitamin b12"));
    assert.ok(
      filterMedicationsByPrefix("cal", { extraNames: ["calcium"] }).includes("calcium")
    );
  });
});
