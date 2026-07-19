import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  evidenceDisplayLabel,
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

  it("labels MedlinePlus without a Supporting hierarchy prefix", () => {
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
    assert.equal(links[0].label, "MedlinePlus · Ibuprofen · Patient drug information");
    assert.doesNotMatch(links[0].label, /Supporting/i);
    assert.match(links[0].url, /medlineplus\.gov\/druginfo\/meds\//);
  });

  it("includes supporting_references as equal co-source labels", () => {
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
    assert.equal(links[1].label, "MedlinePlus · Amoxicillin · Patient drug information");
    assert.doesNotMatch(links[1].label, /Supporting/i);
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
    assert.ok(["patient_education", "co_source"].includes(links[1].role));
    assert.match(links[1].url, /medlineplus\.gov\/druginfo\/meds\//);
    assert.equal(
      links[1].label,
      "MedlinePlus · Sulfamethoxazole and Trimethoprim · Patient drug information"
    );
    assert.doesNotMatch(links[1].label, /Supporting/i);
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
    assert.ok(
      links.some(
        (link) => /medlineplus/i.test(link.url) && isReservedCoSourceRole(link.role)
      )
    );
  });

  it("labels pregnancy OR co-sources equally for lisinopril-style cards", () => {
    const links = evidenceLinksForAction({
      evidence_domain: "Reproductive Safety",
      evidence_source: "MedlinePlus",
      match_type: "medlineplus_pregnancy",
      evidence: [
        {
          source: "MedlinePlus",
          role: "primary",
          reference_url: "https://medlineplus.gov/druginfo/meds/a692230.html",
          document_title: "Lisinopril",
          section: "Patient drug information",
        },
        {
          source: "FDA DailyMed",
          role: "supporting",
          section: "Pregnancy",
          document_title: "LISINOPRIL tablet",
          reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
        },
        {
          source: "MotherToBaby",
          role: "supporting",
          reference_url: "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
        },
      ],
    });
    assert.equal(links.length, 3);
    assert.equal(
      links[0].label,
      "MedlinePlus · Lisinopril · Patient drug information"
    );
    assert.equal(links[1].label, "FDA DailyMed · LISINOPRIL tablet · Pregnancy");
    assert.equal(links[2].label, "MotherToBaby · Fact sheet");
    for (const link of links) {
      assert.doesNotMatch(link.label, /Supporting/i);
    }
  });

  it("rewrites pharmacist-curated / Lexicomp source labels to FDA DailyMed", () => {
    const links = evidenceLinksForAction({
      source_label: "Pharmacist-curated (Lexicomp-validated)",
      reference_url:
        "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=methotrexate",
    });
    assert.equal(links.length, 1);
    assert.equal(links[0].label, "FDA DailyMed");
    assert.match(links[0].url, /dailymed/);
  });
});

describe("evidenceDisplayLabel", () => {
  it("never prefixes Supporting for MedlinePlus co-sources", () => {
    assert.equal(
      evidenceDisplayLabel({
        source: "MedlinePlus",
        role: "patient_education",
        document_title: "Lisinopril",
        section: "Patient drug information",
      }),
      "MedlinePlus · Lisinopril · Patient drug information"
    );
  });

  it("defaults MotherToBaby section to Fact sheet", () => {
    assert.equal(
      evidenceDisplayLabel({ source: "MotherToBaby" }),
      "MotherToBaby · Fact sheet"
    );
  });
});

describe("evidenceProvenanceLabel", () => {
  it("returns source only as no-URL fallback (no domain prefix)", () => {
    assert.equal(
      evidenceProvenanceLabel({
        evidence_domain: "Medication Safety",
        evidence_source: "DailyMed",
      }),
      "DailyMed"
    );
  });

  it("returns MedlinePlus for MedlinePlus-only pregnancy (no Reproductive Safety prefix)", () => {
    assert.equal(
      evidenceProvenanceLabel({
        evidence_domain: "Reproductive Safety",
        evidence_source: "MedlinePlus",
      }),
      "MedlinePlus"
    );
  });

  it("returns null when provenance is absent", () => {
    assert.equal(evidenceProvenanceLabel({}), null);
  });

  it("ignores domain-only provenance (source required for fallback line)", () => {
    assert.equal(
      evidenceProvenanceLabel({ evidence_domain: "Medication Safety" }),
      null
    );
  });

  it("cards prefer links over provenance — both present means links only", () => {
    const action = {
      evidence_source: "DailyMed",
      evidence: [
        {
          source: "DailyMed",
          section: "contraindications",
          reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=example",
        },
      ],
    };
    const links = evidenceLinksForAction(action);
    assert.ok(links.length > 0);
    // UI rule: when links exist, do not also render evidenceProvenanceLabel.
    assert.equal(evidenceProvenanceLabel(action), "DailyMed");
    assert.ok(links.some((link) => /dailymed/i.test(link.label)));
  });
});

describe("medlineplus primary pregnancy link", () => {
  it("does not prefix Supporting when MedlinePlus is primary role", () => {
    const links = evidenceLinksForAction({
      evidence_domain: "Reproductive Safety",
      evidence_source: "MedlinePlus",
      match_type: "medlineplus_pregnancy",
      evidence: [
        {
          source: "MedlinePlus",
          role: "primary",
          reference_url: "https://medlineplus.gov/druginfo/meds/a684026.html",
          document_title: "Sulfamethoxazole and Trimethoprim",
          section: "Patient drug information",
        },
      ],
    });
    assert.equal(links.length, 1);
    assert.equal(links[0].role, "primary");
    assert.doesNotMatch(links[0].label, /^Supporting ·/);
    assert.match(links[0].label, /MedlinePlus/);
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

function isReservedCoSourceRole(role) {
  const value = String(role || "").toLowerCase();
  return (
    value === "patient_education"
    || value === "supporting"
    || value === "supporting_validation"
    || value === "co_source"
  );
}
