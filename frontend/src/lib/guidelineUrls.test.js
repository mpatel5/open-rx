import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  AGS_BEERS_CRITERIA_URL,
  lookupGuidelineUrl,
  resolveGuidelineUrl,
} from "./guidelineUrls.js";

describe("guidelineUrls", () => {
  it("resolves AGS Beers Criteria to Geriatrics Care Online", () => {
    assert.equal(lookupGuidelineUrl({ label: "AGS Beers Criteria" }), AGS_BEERS_CRITERIA_URL);
  });

  it("keeps PMC Beers links as provenance and resolves navigation from registry", () => {
    assert.equal(
      resolveGuidelineUrl("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/"),
      null,
    );
    assert.equal(
      lookupGuidelineUrl({ label: "AGS Beers Criteria" }),
      AGS_BEERS_CRITERIA_URL,
    );
  });

  it("resolves KDIGO and ADA guideline homes", () => {
    assert.equal(lookupGuidelineUrl({ label: "KDIGO CKD Guideline" }), "https://kdigo.org/guidelines/");
    assert.equal(
      lookupGuidelineUrl({ label: "ADA Standards of Care" }),
      "https://diabetesjournals.org/care/issue/49/Supplement_1",
    );
  });
});
