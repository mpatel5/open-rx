import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyCostForm,
  applyCostPack,
  applyCostSkipDetail,
  applyCostStrength,
  costCatalogQueryName,
  costFormFromProfile,
  costFormReadyToSubmit,
  costProfileFromForm,
  detailFromCostplusOptions,
  emptyCostForm,
  extractCatalogStrength,
  loadCostplusDetail,
  medicationNamesFromCostProfile,
  needsFormChoice,
  needsPackChoice,
  needsStrengthChoice,
  parseMedicationEntry,
  setCostMedDetail,
  visibleCostCards,
} from "./costIntakeForm.js";

describe("costIntakeForm progressive details", () => {
  it("medicationNamesFromCostProfile flattens structured meds", () => {
    assert.deepEqual(
      medicationNamesFromCostProfile({
        medications: ["a", { name: "b", strength: "10mg" }, { name: "" }],
      }),
      ["a", "b"],
    );
  });

  it("asks form before strength when multiple forms exist", () => {
    const detail = {
      optionsStatus: "ready",
      forms: [
        { id: "Cream", label: "Cream" },
        { id: "Ointment", label: "Ointment" },
      ],
      strengths: [{ id: "0.05%", label: "0.05%" }],
      packs: [
        { id: "1", label: "15 g", pack_size: 15, strength: "0.05%", form: "Cream" },
        { id: "2", label: "30 g", pack_size: 30, strength: "0.05%", form: "Ointment" },
      ],
    };
    assert.equal(needsFormChoice(detail), true);
    assert.equal(needsStrengthChoice(detail), false);
    let form = emptyCostForm(["clobetasol"]);
    form = { ...form, medsConfirmed: true, details: { clobetasol: detail } };
    assert.equal(visibleCostCards(form).at(-1).id, "form:clobetasol");
    form = applyCostForm(form, "clobetasol", "Cream");
    form = setCostMedDetail(form, "clobetasol", {
      strength: "0.05%",
      packs: [
        { id: "1", label: "15 g", pack_size: 15, strength: "0.05%", form: "Cream" },
        { id: "3", label: "60 g", pack_size: 60, strength: "0.05%", form: "Cream" },
      ],
    });
    assert.equal(needsPackChoice(form.details.clobetasol), true);
    assert.equal(visibleCostCards(form).at(-1).id, "pack:clobetasol");
  });

  it("needs pack choice after strength when multiple packs", () => {
    const detail = {
      optionsStatus: "ready",
      form: "Cream",
      forms: [{ id: "Cream", label: "Cream" }],
      strength: "0.05%",
      strengths: [{ id: "0.05%", label: "0.05%" }],
      packs: [
        { id: "1", label: "15 g", pack_size: 15, strength: "0.05%", form: "Cream" },
        { id: "2", label: "30 g", pack_size: 30, strength: "0.05%", form: "Cream" },
      ],
    };
    assert.equal(needsStrengthChoice(detail), false);
    assert.equal(needsPackChoice(detail), true);
    let form = emptyCostForm(["clobetasol"]);
    form = { ...form, medsConfirmed: true, details: { clobetasol: detail } };
    assert.equal(visibleCostCards(form).at(-1).id, "pack:clobetasol");
    form = applyCostPack(form, "clobetasol", { pack_size: 30 });
    assert.equal(costFormReadyToSubmit(form), true);
    assert.deepEqual(costProfileFromForm(form).medications[0], {
      name: "clobetasol",
      form: "Cream",
      strength: "0.05%",
      pack_size: 30,
      sample_pack_size: 30,
    });
  });

  it("skip completes the detail without strength", () => {
    let form = emptyCostForm(["metformin"]);
    form = setCostMedDetail(
      { ...form, medsConfirmed: true },
      "metformin",
      {
        optionsStatus: "ready",
        forms: [{ id: "Tablet", label: "Tablet" }],
        form: "Tablet",
        strengths: [
          { id: "500mg", label: "500mg" },
          { id: "1000mg", label: "1000mg" },
        ],
        packs: [],
      },
    );
    assert.equal(costFormReadyToSubmit(form), false);
    form = applyCostSkipDetail(form, "metformin");
    assert.equal(costFormReadyToSubmit(form), true);
    assert.deepEqual(costProfileFromForm(form).medications, ["metformin"]);
  });

  it("applyCostStrength clears prior pack_size", () => {
    let form = emptyCostForm(["x"]);
    form = setCostMedDetail(form, "x", { strength: "10mg", pack_size: 30 });
    form = applyCostStrength(form, "x", "20mg");
    assert.equal(form.details.x.strength, "20mg");
    assert.equal(form.details.x.pack_size, undefined);
  });

  it("applyCostForm clears strength and pack", () => {
    let form = emptyCostForm(["x"]);
    form = setCostMedDetail(form, "x", {
      form: "Tablet",
      strength: "10mg",
      pack_size: 30,
    });
    form = applyCostForm(form, "x", "Cream");
    assert.equal(form.details.x.form, "Cream");
    assert.equal(form.details.x.strength, undefined);
    assert.equal(form.details.x.pack_size, undefined);
  });

  it("detailFromCostplusOptions auto-fills unique form/strength/pack", () => {
    const detail = detailFromCostplusOptions({
      forms: [{ id: "Tablet", label: "Tablet", pack_count: 1 }],
      strengths: [{ id: "20mg", label: "20mg", pack_count: 1 }],
      packs: [{ id: "sku", label: "1000 ea", pack_size: 1000, strength: "20mg", form: "Tablet" }],
      auto_form: "Tablet",
      auto_strength: "20mg",
      auto_pack: { pack_size: 1000, strength: "20mg", form: "Tablet" },
    });
    assert.equal(detail.form, "Tablet");
    assert.equal(detail.strength, "20mg");
    assert.equal(detail.pack_size, 1000);
  });

  it("costCatalogQueryName strips embedded strength for catalog lookup", () => {
    assert.equal(costCatalogQueryName("Advair Diskus 250-50mcg"), "Advair Diskus");
    assert.equal(costCatalogQueryName("atorvastatin 20mg"), "atorvastatin");
    assert.equal(costCatalogQueryName("ibuprofen PRN"), "ibuprofen");
    assert.equal(costCatalogQueryName("warfarin 5 mg daily"), "warfarin");
  });

  it("parseMedicationEntry splits chart-style medication strings", () => {
    assert.deepEqual(parseMedicationEntry("warfarin 5 mg daily"), {
      name: "warfarin",
      strengthHint: "5mg",
    });
    assert.deepEqual(parseMedicationEntry("ibuprofen PRN"), {
      name: "ibuprofen",
      strengthHint: undefined,
    });
    assert.deepEqual(parseMedicationEntry("metformin 1000 mg BID"), {
      name: "metformin",
      strengthHint: "1000mg",
    });
  });

  it("extractCatalogStrength reads combo and simple strengths from names", () => {
    assert.equal(extractCatalogStrength("Advair Diskus 250-50mcg"), "250-50mcg");
    assert.equal(extractCatalogStrength("lisinopril 10 mg"), "10mg");
    assert.equal(extractCatalogStrength("metformin"), undefined);
  });

  it("loadCostplusDetail refetches quantities after form and strength resolve", async () => {
    const calls = [];
    const fetchOptions = async (catalogName, filters = {}) => {
      calls.push({ catalogName, ...filters });
      if (filters.form === "Tablet" && filters.strength === "10mg") {
        return {
          forms: [{ id: "Tablet", label: "Tablet" }],
          strengths: [{ id: "10mg", label: "10mg" }],
          packs: [
            { id: "a", label: "30 count", sample_pack_size: "30 count", pack_size: "30 count", strength: "10mg", form: "Tablet" },
            { id: "b", label: "90 count", sample_pack_size: "90 count", pack_size: "90 count", strength: "10mg", form: "Tablet" },
          ],
          auto_form: "Tablet",
          auto_strength: "10mg",
        };
      }
      return {
        forms: [{ id: "Tablet", label: "Tablet" }],
        strengths: [{ id: "10mg", label: "10mg" }],
        packs: [
          { id: "bulk", label: "1000 ea", pack_size: 1000, strength: "10mg", form: "Tablet" },
        ],
        auto_form: "Tablet",
        auto_strength: "10mg",
      };
    };

    const detail = await loadCostplusDetail("lisinopril 10mg", fetchOptions);
    assert.equal(calls.length, 2);
    assert.equal(calls[1].form, "Tablet");
    assert.equal(calls[1].strength, "10mg");
    assert.equal(detail.packs.length, 2);
    assert.equal(detail.packs[0].sample_pack_size, "30 count");
    assert.equal(needsPackChoice(detail), true);
  });

  it("visibleCostCards keeps detail summaries visible after answered", () => {
    const form = {
      medsConfirmed: true,
      medications: ["Advair Diskus 250-50mcg"],
      details: {
        "Advair Diskus 250-50mcg": {
          optionsStatus: "ready",
          form: "Aerosol Powder Inhaler",
          strength: "250-50mcg",
          pack_size: "1 Aerosol Powder Inhaler",
          pack_label: "1 Aerosol Powder Inhaler",
        },
      },
    };
    const reviewed = visibleCostCards(form, { answered: true });
    assert.deepEqual(
      reviewed.map((card) => card.id),
      [
        "medications",
        "form:Advair Diskus 250-50mcg",
        "strength:Advair Diskus 250-50mcg",
        "pack:Advair Diskus 250-50mcg",
        "submit",
      ],
    );
  });

  it("visibleCostCards keeps detail summaries visible before answered when complete", () => {
    const form = {
      medsConfirmed: true,
      medications: ["lisinopril 10mg"],
      details: {
        "lisinopril 10mg": {
          optionsStatus: "ready",
          form: "Tablet",
          strength: "10mg",
          pack_size: "90 count",
          pack_label: "90 count",
        },
      },
    };
    const cards = visibleCostCards(form);
    assert.deepEqual(
      cards.map((card) => card.id),
      [
        "medications",
        "form:lisinopril 10mg",
        "strength:lisinopril 10mg",
        "pack:lisinopril 10mg",
        "submit",
      ],
    );
  });

  it("costFormFromProfile restores submitted medication details", () => {
    const form = costFormFromProfile({
      medications: [{
        name: "lisinopril 10mg",
        form: "Tablet",
        strength: "10mg",
        pack_size: "90 count",
        pack_label: "90 count",
      }],
    });
    assert.equal(form.medsConfirmed, true);
    assert.equal(form.details["lisinopril 10mg"].strength, "10mg");
    assert.equal(form.details["lisinopril 10mg"].pack_label, "90 count");
  });
});
