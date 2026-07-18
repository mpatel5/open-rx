import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { evidenceLinksForAction, evidenceProvenanceLabel } from "./evidenceLinks.js";

describe("evidenceLinksForAction", () => {
  it("prefers DailyMed drugInfo links", () => {
    const links = evidenceLinksForAction({
      evidence: [{
        source: "FDA DailyMed",
        url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc-123",
      }],
    });
    assert.equal(links.length, 1);
    assert.equal(links[0].label, "FDA DailyMed");
    assert.match(links[0].url, /drugInfo\.cfm\?setid=/);
  });

  it("falls back to evidence_metadata and top-level reference_url", () => {
    const links = evidenceLinksForAction({
      evidence: [],
      evidence_metadata: {
        source: "MotherToBaby",
        reference_url: "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
      },
      reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=mtx",
    });
    assert.equal(links.length, 2);
  });

  it("includes DailyMed section and label title in the display label", () => {
    const links = evidenceLinksForAction({
      evidence: [{
        source: "FDA DailyMed",
        section: "Pregnancy",
        document_title: "ABSORICA (isotretinoin) capsules",
        reference_url:
          "https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=abc&type=display#section-42228-7",
      }],
    });
    assert.equal(links.length, 1);
    assert.match(links[0].label, /FDA DailyMed/);
    assert.match(links[0].label, /ABSORICA/);
    assert.match(links[0].label, /Pregnancy/);
    assert.match(links[0].url, /#section-42228-7/);
  });

  it("labels MedlinePlus patient drug information links", () => {
    const links = evidenceLinksForAction({
      evidence: [{
        source: "MedlinePlus",
        section: "Patient drug information",
        document_title: "Ibuprofen",
        reference_url: "https://medlineplus.gov/druginfo/meds/a682159.html",
      }],
    });
    assert.equal(links.length, 1);
    assert.equal(links[0].label, "MedlinePlus · Ibuprofen · Patient drug information");
    assert.match(links[0].url, /medlineplus\.gov\/druginfo\/meds\//);
  });
});

describe("evidenceProvenanceLabel", () => {
  it("formats domain and source", () => {
    assert.equal(
      evidenceProvenanceLabel({
        evidence_domain: "Medication Safety",
        evidence_source: "DailyMed",
      }),
      "Medication Safety · DailyMed"
    );
  });

  it("returns null when provenance is absent", () => {
    assert.equal(evidenceProvenanceLabel({}), null);
  });
});
