import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  evidenceLinksForAction,
  evidenceProvenanceLabel,
  medlineplusConsistencyNote,
} from "./evidenceLinks.js";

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
        role: "patient_education",
      }],
    });
    assert.equal(links.length, 1);
    assert.equal(links[0].label, "Supporting · MedlinePlus · Ibuprofen · Patient drug information");
    assert.match(links[0].url, /medlineplus\.gov\/druginfo\/meds\//);
  });

  it("includes supporting_references without duplicating evidence URLs", () => {
    const links = evidenceLinksForAction({
      evidence: [{
        source: "FDA DailyMed",
        section: "contraindications",
        reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=amox",
      }],
      supporting_references: [{
        source: "MedlinePlus",
        title: "Amoxicillin",
        url: "https://medlineplus.gov/druginfo/meds/a685001.html",
        role: "patient_education",
        section: "Patient drug information",
      }],
      medlineplus_status: "supports",
    });
    assert.equal(links.length, 2);
    assert.match(links[0].label, /FDA DailyMed/);
    assert.match(links[1].label, /Supporting · MedlinePlus/);
  });

  it("keeps both DailyMed and MedlinePlus clickable on allergy findings", () => {
    const links = evidenceLinksForAction({
      evidence_domain: "Medication Safety",
      evidence_source: "DailyMed",
      medlineplus_status: "supports",
      evidence: [
        {
          source: "FDA DailyMed SPL",
          section: "contraindications",
          reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=bactrim",
          role: "primary",
        },
        {
          source: "RxNorm ingredient identity",
          section: "Ingredient identity",
          reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=bactrim",
          role: "mechanism",
        },
        {
          source: "MedlinePlus",
          section: "Patient drug information",
          reference_url: "https://medlineplus.gov/druginfo/meds/a682255.html",
          document_title: "Sulfamethoxazole and Trimethoprim",
          role: "patient_education",
        },
      ],
      supporting_references: [{
        source: "MedlinePlus",
        title: "Sulfamethoxazole and Trimethoprim",
        url: "https://medlineplus.gov/druginfo/meds/a682255.html",
        role: "patient_education",
        section: "Patient drug information",
      }],
    });
    assert.equal(links.length, 2);
    assert.equal(links[0].role, "primary");
    assert.match(links[0].url, /dailymed\.nlm\.nih\.gov/);
    assert.match(links[0].label, /FDA DailyMed/);
    assert.equal(links[1].role, "patient_education");
    assert.match(links[1].url, /medlineplus\.gov\/druginfo\/meds\//);
    assert.match(links[1].label, /Supporting · MedlinePlus/);
    assert.match(links[1].label, /Sulfamethoxazole/);
  });

  it("never drops MedlinePlus when many primary links compete for the slot", () => {
    const links = evidenceLinksForAction({
      evidence: [
        { source: "FDA DailyMed", url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=1" },
        { source: "MotherToBaby", url: "https://mothertobaby.org/fact-sheets/a/" },
        { source: "LactMed", url: "https://www.ncbi.nlm.nih.gov/books/NBK501922/" },
        { source: "ADA", url: "https://diabetesjournals.org/care/a" },
        { source: "KDIGO", url: "https://kdigo.org/a" },
        {
          source: "MedlinePlus",
          url: "https://medlineplus.gov/druginfo/meds/a682255.html",
          role: "patient_education",
          title: "Sulfamethoxazole and Trimethoprim",
          section: "Patient drug information",
        },
      ],
    });
    assert.ok(links.some((link) => /dailymed/i.test(link.url)));
    assert.ok(links.some((link) => /medlineplus/i.test(link.url) && link.role === "patient_education"));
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

describe("medlineplusConsistencyNote", () => {
  it("is silent when MedlinePlus supports the finding", () => {
    assert.equal(medlineplusConsistencyNote({ medlineplus_status: "supports" }), null);
  });

  it("notes unavailable without hiding the alert", () => {
    assert.match(
      medlineplusConsistencyNote({ medlineplus_status: "unavailable" }),
      /FDA label evidence still applies/i
    );
  });

  it("notes unclear phrasing without hiding the alert", () => {
    assert.match(
      medlineplusConsistencyNote({ medlineplus_status: "unclear" }),
      /not clearly matched/i
    );
  });
});
