import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyMedSuggestion,
  currentMedToken,
  filterMedicationsByPrefix,
  filterMedicationsPreservingOrder,
  isMedicationPrefix,
  medicationSuggestionLimit,
  medicationSuggestionsFromApiResponse,
  rememberMedicationNames,
  suggestMedications,
  suggestionDisplay,
  suggestionName,
} from "./medAutocomplete.js";

describe("medAutocomplete", () => {
  it("does not ship a hardcoded local drug catalog", () => {
    assert.deepEqual(filterMedicationsByPrefix("methadone"), []);
    assert.deepEqual(suggestMedications("met", { limit: 24 }), []);
    assert.equal(isMedicationPrefix("met"), false);
    assert.ok(
      suggestMedications("metha", {
        limit: 24,
        extraNames: ["Methadone", "Methotrexate"],
      }).includes("Methadone"),
    );
  });

  it("requests a larger pool for short prefixes so long names are not truncated", () => {
    assert.equal(medicationSuggestionLimit("m"), 600);
    assert.equal(medicationSuggestionLimit("me"), 600);
    assert.equal(medicationSuggestionLimit("meth"), 80);
    assert.equal(medicationSuggestionLimit("methadone"), 40);
  });

  it("maps API autocomplete rows and keeps methadone from the server list", () => {
    const rows = medicationSuggestionsFromApiResponse({
      suggestions: [
        { name: "Methadone", display_name: "Methadone (oral tablet)", dose_form_label: "oral tablet" },
        { name: "Methadone HCL", display_name: "Methadone HCL (oral tablet)" },
        { name: "Methotrexate", display_name: "Methotrexate (oral tablet)" },
        { name: "Indomethacin", display_name: "Indomethacin (oral capsule)" },
      ],
    }, "metha", { limit: 40 });
    assert.deepEqual(
      rows.map((row) => row.name),
      ["Methadone", "Methadone HCL"],
    );
    assert.equal(rows[0].display_name, "Methadone (oral tablet)");
  });

  it("uses the current line for multi-line lists", () => {
    assert.equal(currentMedToken("metformin\nliso"), "liso");
    assert.equal(applyMedSuggestion("metformin\nliso", "lisinopril"), "metformin\nlisinopril");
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
      [],
    );
    assert.deepEqual(
      filterMedicationsByPrefix("egg", { extraNames: foods }),
      [],
    );
  });

  it("still suggests vitamins and minerals when provided from the API session", () => {
    const suggestions = filterMedicationsByPrefix("vit", {
      extraNames: ["vitamin d", "vitamin b12", "calcium"],
    });
    assert.ok(suggestions.includes("vitamin d"));
    assert.ok(suggestions.includes("vitamin b12"));
    assert.ok(
      filterMedicationsByPrefix("cal", { extraNames: ["calcium"] }).includes("calcium"),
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
      ],
    );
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
