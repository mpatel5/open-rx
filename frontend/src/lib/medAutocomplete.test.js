import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyMedSuggestion,
  currentMedToken,
  filterMedicationsByPrefix,
  filterMedicationsPreservingOrder,
  isMedicationPrefix,
  rememberMedicationNames,
  suggestMedications,
  suggestionDisplay,
  suggestionName,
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

  it("preserves server order instead of alphabetizing", () => {
    const ranked = [
      "Penicillin G Potassium",
      "Penicillin V Potassium",
      "Penicillamine",
      "Penicillin G Sodium",
    ];
    assert.deepEqual(
      filterMedicationsPreservingOrder("penicillin", ranked, { limit: 10 }),
      [
        "Penicillin G Potassium",
        "Penicillin V Potassium",
        "Penicillin G Sodium",
      ]
    );
    // Alphabetical local filter would put Penicillamine first — must not when preserving.
    const alpha = filterMedicationsByPrefix("peni", {
      limit: 10,
      extraNames: ranked,
    });
    assert.equal(alpha[0], "Penicillamine");
  });

  it("keeps clean name for pick and labeled display for UI", () => {
    const rows = [
      {
        name: "Penicillin G Sodium",
        display_name: "Penicillin G Sodium (IV injection)",
        dose_form_label: "IV injection",
      },
      {
        name: "Penicillin V Potassium",
        display_name: "Penicillin V Potassium (oral tablet)",
        dose_form_label: "oral tablet",
      },
      { name: "Penicillamine", display_name: "Penicillamine" },
    ];
    assert.equal(suggestionName(rows[0]), "Penicillin G Sodium");
    assert.equal(suggestionDisplay(rows[0]), "Penicillin G Sodium (IV injection)");
    assert.equal(suggestionDisplay(rows[2]), "Penicillamine");

    const filtered = filterMedicationsPreservingOrder("penicillin", rows, { limit: 10 });
    assert.equal(filtered.length, 2);
    assert.equal(suggestionName(filtered[0]), "Penicillin G Sodium");
    assert.equal(suggestionDisplay(filtered[0]), "Penicillin G Sodium (IV injection)");

    const catalog = rememberMedicationNames(new Map(), rows);
    assert.equal(catalog.get("penicillin g sodium"), "Penicillin G Sodium");
    assert.ok(![...catalog.keys()].some((k) => k.includes("(")));
  });
});
