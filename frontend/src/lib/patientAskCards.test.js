import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  formatAllergyLabelWithSeverity,
  labWhyForKey,
  recommendAllergyOptions,
  recommendLabPanels,
} from "./adaptiveIntake.js";
import {
  askAnswerEvidenceLinks,
  askCardLinks,
  askCardText,
  askQuestionTopic,
  buildAskCards,
  cheaperAlternativesForDisplay,
  COST_PLUS_DRUGS_URL,
  costSourceAttribution,
  filterEvidenceLinksForAsk,
  formatAskAnswerEvidence,
  formatMonthlyCost,
  medicationPricesForDisplay,
} from "./patientAskCards.js";
import {
  buildImmediateAllergyAction,
  buildPatientFindingSections,
  computeReviewCompleteness,
  enrichAnalysisWithIntake,
} from "./patientReviewPresentation.js";

describe("regimen allergy questionnaire", () => {
  it("fallback chips include common classes plus list/Other/NKDA", () => {
    const options = recommendAllergyOptions([
      "Penicillin G Potassium",
      "ciprofloxacin",
    ]);
    const labels = options.map((o) => o.label);
    assert.deepEqual(labels, [
      "Penicillin or related antibiotics",
      "Sulfa antibiotics",
      "Aspirin or salicylates",
      "NSAIDs",
      "Any medication in your current list",
      "Another medication",
      "No known drug allergies",
    ]);
    assert.ok(!labels.includes("Fluoroquinolones"));
    assert.ok(!labels.includes("Statins"));
  });
});

describe("lab prompt why copy", () => {
  it("exposes trust-building why text for engine-requested labs", () => {
    assert.match(labWhyForKey("creatinine"), /label recommends monitoring renal function/i);
    assert.deepEqual(recommendLabPanels(["lisinopril"]), []);
  });
});

describe("medicationPricesForDisplay", () => {
  it("lists every medicine including unavailable prices", () => {
    const prices = medicationPricesForDisplay({
      summary: {
        cost: {
          medication_prices: [
            { medication: "atorvastatin", estimated_monthly_cost: 11.5, has_price: true },
            { medication: "specialty-cream", estimated_monthly_cost: null, has_price: false },
          ],
        },
      },
    });
    assert.equal(prices.length, 2);
    assert.equal(prices[0].medication, "atorvastatin");
    assert.equal(prices[0].has_price, true);
    assert.equal(prices[0].price_source, "Cost Plus Drugs");
    assert.equal(prices[1].medication, "specialty-cream");
    assert.equal(prices[1].has_price, false);
  });

  it("surfaces Cost Plus catalog product name alongside entered medication", () => {
    const prices = medicationPricesForDisplay({
      summary: {
        cost: {
          medication_prices: [
            {
              medication: "Zestril",
              estimated_monthly_cost: 5.21,
              has_price: true,
              catalog_product: "Lisinopril 5mg Tablet",
              match_display: "Lisinopril",
            },
          ],
        },
      },
    });
    assert.equal(prices[0].medication, "Zestril");
    assert.equal(prices[0].catalog_product, "Lisinopril 5mg Tablet");
    assert.equal(prices[0].estimated_monthly_cost, 5.21);
  });

  it("falls back to patient_report prices", () => {
    const prices = medicationPricesForDisplay({
      summary: { cost: { medication_prices: [] } },
      result: {
        patient_report: {
          medication_prices: [
            { medication: "metformin", estimated_monthly_cost: 12.5 },
          ],
        },
      },
    });
    assert.equal(prices.length, 1);
    assert.equal(formatMonthlyCost(prices[0].estimated_monthly_cost), "$12.50");
  });

  it("surfaces price_source from summary.cost", () => {
    const prices = medicationPricesForDisplay({
      summary: {
        cost: {
          source: "Cost Plus Drugs",
          medication_prices: [
            {
              medication: "metformin",
              estimated_monthly_cost: 12.5,
              has_price: true,
              price_source: "Cost Plus Drugs",
            },
          ],
        },
      },
    });
    assert.equal(prices[0].price_source, "Cost Plus Drugs");
    assert.equal(
      costSourceAttribution({
        summary: { cost: { source: "Cost Plus Drugs Local Database" } },
      }),
      "Cash estimate · Cost Plus Drugs · before shipping"
    );
    assert.equal(COST_PLUS_DRUGS_URL, "https://www.costplusdrugs.com");
  });

  it("passes brand/generic presentation fields through", () => {
    const prices = medicationPricesForDisplay({
      summary: {
        cost: {
          medication_prices: [
            {
              medication: "Advair Diskus 115/21 mcg inhaler",
              estimated_monthly_cost: 580.39,
              has_price: true,
              prescription_kind: "brand",
              generic_available: true,
              equivalent_generic_product: "Fluticasone-Salmeterol 115-21 mcg/act Aerosol Inhalation",
            },
            {
              medication: "Lisinopril 10 mg tablet",
              estimated_monthly_cost: 6.18,
              has_price: true,
              prescription_kind: "generic",
            },
          ],
        },
      },
    });
    assert.equal(prices[0].prescription_kind, "brand");
    assert.equal(prices[0].generic_available, true);
    assert.equal(prices[1].prescription_kind, "generic");
    assert.equal(prices[1].generic_available, null);
  });
});

describe("cheaperAlternativesForDisplay", () => {
  it("surfaces combination suggestions from summary.cost", () => {
    const block = cheaperAlternativesForDisplay({
      summary: {
        cost: {
          cheaper_alternatives: {
            headline: "Cheaper alternatives to discuss with your doctor or pharmacist",
            suggestions: [
              {
                kind: "combination",
                title: "Lisinopril / HCTZ instead of lisinopril + hydrochlorothiazide",
                plain_language: "A single combination tablet may replace separate pills.",
                alternative_name: "Lisinopril / HCTZ",
                alternative_monthly_cost: 5.44,
                estimated_monthly_savings: 5.2,
                price_source: "Cost Plus Drugs",
              },
            ],
          },
        },
      },
    });
    assert.ok(block);
    assert.match(block.headline, /cheaper alternatives/i);
    assert.equal(block.suggestions.length, 1);
    assert.equal(block.suggestions[0].alternative_monthly_cost, 5.44);
  });

  it("returns null when no suggestions", () => {
    assert.equal(
      cheaperAlternativesForDisplay({ summary: { cost: { medication_prices: [] } } }),
      null
    );
  });
});

describe("buildAskCards", () => {
  it("prefers finding-derived allergy questions over generic necessity prompts", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 40 },
        medications: [
          { generic_name: "Penicillin G Potassium", disposition: "Continue" },
          { generic_name: "metformin", disposition: "Continue" },
        ],
        actions: [
          {
            id: "1",
            priority: "Critical",
            urgency: "Immediate",
            medication: "Penicillin G Potassium",
            category: "allergy",
            action: "Immediate action",
            reason: "Anaphylaxis to penicillins while taking penicillin",
            plain_language: "Severe allergy conflict",
          },
        ],
        cost: {
          estimated_monthly_regimen_cost: 20,
          medication_prices: [
            { medication: "metformin", estimated_monthly_cost: 12 },
          ],
        },
        patient_messages: {
          questions_for_your_doctor: ["Are all of my medicines still necessary?"],
        },
        data_quality: { missing: [] },
      },
    });

    assert.ok(cards.some((card) => /anaphylaxis/i.test(askCardText(card)) && /Penicillin/i.test(askCardText(card))));
    assert.ok(!cards.some((card) => /are all of my medicines still necessary/i.test(askCardText(card))));
    assert.equal(askCardText(cards[cards.length - 1]).toLowerCase().includes("cost"), true);
  });

  it("builds medication-specific cards from findings and regimen", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 32, sex: "female", pregnant: true },
        medications: [
          { generic_name: "methotrexate", disposition: "Continue" },
          { generic_name: "ibuprofen", disposition: "Stop" },
          { generic_name: "warfarin", disposition: "Continue" },
        ],
        actions: [
          {
            id: "1",
            priority: "High",
            medication: "methotrexate",
            category: "pregnancy",
            action: "Review methotrexate in pregnancy",
            reason: "Contraindicated in pregnancy",
          },
          {
            id: "2",
            priority: "High",
            medication: "Ibuprofen + Warfarin",
            category: "interaction",
            action: "Review interaction",
          },
        ],
        cost: {
          estimated_monthly_regimen_cost: 35,
          medication_prices: [
            { medication: "methotrexate", estimated_monthly_cost: 12.95 },
            { medication: "ibuprofen", estimated_monthly_cost: 10.88 },
          ],
        },
        patient_messages: {
          questions_for_your_doctor: ["Is ibuprofen safe with my blood thinner?"],
        },
        data_quality: { missing: [{ label: "Creatinine", domain: "Labs" }] },
      },
      result: { patient_report: {} },
    });

    assert.ok(cards.some((card) => askCardText(card) === "Is ibuprofen safe with my blood thinner?"));
    assert.ok(cards.some((card) => /methotrexate/i.test(askCardText(card)) && /pregnan/i.test(askCardText(card))));
    assert.ok(cards.some((card) => /ibuprofen/i.test(askCardText(card))));
    assert.ok(cards.some((card) => /cost/i.test(askCardText(card))));
    assert.equal(askCardText(cards[cards.length - 1]).toLowerCase().includes("cost"), true);
    assert.ok(cards.every((card) => !/^are any of my medicines risky together\?$/i.test(askCardText(card))));
    assert.ok(cards.length <= 6);
  });

  it("always includes a cost follow-up when prices exist", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 40 },
        medications: [
          { generic_name: "atorvastatin", disposition: "Continue" },
          { generic_name: "lisinopril", disposition: "Continue" },
        ],
        actions: [
          { id: "1", priority: "High", medication: "atorvastatin", category: "hepatic", action: "Monitor liver" },
          { id: "2", priority: "High", medication: "lisinopril", category: "renal", action: "Review kidney dosing" },
        ],
        cost: {
          estimated_monthly_regimen_cost: 22,
          medication_prices: [
            { medication: "atorvastatin", estimated_monthly_cost: 11.5 },
            { medication: "lisinopril", estimated_monthly_cost: 10.5 },
          ],
        },
        patient_messages: {
          questions_for_your_doctor: [
            "Should any doses be lower because of my kidneys or liver?",
          ],
        },
        data_quality: { missing: [] },
      },
    });
    assert.ok(cards.some((card) => /cost/i.test(askCardText(card))));
    assert.equal(askCardText(cards[cards.length - 1]).toLowerCase().includes("cost"), true);
  });

  it("names medicines in fallbacks when there are no findings", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 40, sex: "male" },
        medications: [
          { generic_name: "metformin", disposition: "Continue" },
          { generic_name: "lisinopril", disposition: "Continue" },
        ],
        actions: [],
        cost: { medication_prices: [] },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    });
    assert.ok(cards.some((card) => /metformin/i.test(askCardText(card))));
    assert.ok(cards.some((card) => /lisinopril/i.test(askCardText(card)) || /metformin/i.test(askCardText(card))));
  });

  it("includes a with-food question for the regimen", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 55 },
        medications: [{ generic_name: "Medrol", disposition: "Continue" }],
        actions: [],
        cost: {
          medication_prices: [
            { medication: "Medrol", estimated_monthly_cost: 18.5 },
          ],
        },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    });
    assert.ok(cards.some((card) => /take Medrol with food/i.test(askCardText(card))));
  });

  it("keeps multi-source evidence on pregnancy/allergy card data for answer matching", () => {
    const cards = buildAskCards({
      summary: {
        patient: { age: 30, sex: "female", pregnant: true },
        medications: [
          { generic_name: "lisinopril", disposition: "Continue" },
          { generic_name: "Penicillin G Potassium", disposition: "Continue" },
        ],
        actions: [
          {
            id: "preg-1",
            priority: "High",
            medication: "lisinopril",
            category: "pregnancy",
            finding_type: "pregnancy_contraindication",
            action: "Review lisinopril in pregnancy",
            reason: "ACE inhibitors are a concern in pregnancy",
            evidence_source: "MedlinePlus",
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
          },
          {
            id: "allergy-1",
            priority: "Critical",
            medication: "Penicillin G Potassium",
            category: "allergy",
            finding_type: "allergy_conflict",
            action: "Allergy conflict",
            reason: "Penicillin allergy while taking penicillin",
            evidence_source: "DailyMed",
            evidence: [{
              source: "FDA DailyMed SPL",
              section: "contraindications",
              reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=penicillin",
              role: "primary",
            }],
            supporting_references: [{
              source: "MedlinePlus",
              title: "Penicillin",
              url: "https://medlineplus.gov/druginfo/meds/a685011.html",
              role: "patient_education",
              section: "Patient drug information",
            }],
          },
        ],
        cost: { medication_prices: [] },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    });

    const pregnancyCard = cards.find((card) => (
      /lisinopril/i.test(askCardText(card)) && /pregnan/i.test(askCardText(card))
    ));
    assert.ok(pregnancyCard);
    const pregLinks = askCardLinks(pregnancyCard);
    assert.ok(pregLinks.some((link) => /medlineplus/i.test(link.url)));
    assert.ok(pregLinks.some((link) => /dailymed/i.test(link.url)));
    assert.ok(pregLinks.some((link) => /mothertobaby/i.test(link.url)));
    for (const link of pregLinks) {
      assert.doesNotMatch(link.label, /Supporting/i);
    }

    const allergyCard = cards.find((card) => (
      /Penicillin|allerg/i.test(askCardText(card))
    ));
    assert.ok(allergyCard);
    const allergyLinks = askCardLinks(allergyCard);
    assert.ok(allergyLinks.some((link) => /dailymed/i.test(link.url)));
    assert.ok(allergyLinks.some((link) => /medlineplus/i.test(link.url)));
    for (const link of allergyLinks) {
      assert.doesNotMatch(link.label, /Supporting/i);
    }
  });

  it("puts equal Source links on the pregnancy ask answer path", () => {
    const analysis = {
      summary: {
        patient: { pregnant: true, age: 32 },
        medications: [{ generic_name: "lisinopril" }],
        actions: [
          {
            id: "preg-1",
            priority: "High",
            medication: "Lisinopril",
            category: "pregnancy",
            finding_type: "pregnancy_contraindication",
            action: "Review lisinopril in pregnancy",
            reason: "ACE inhibitors are a concern in pregnancy",
            evidence: [
              {
                source: "MedlinePlus",
                role: "primary",
                reference_url: "https://medlineplus.gov/druginfo/meds/a692051.html",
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
          },
        ],
        cost: { medication_prices: [] },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    };

    const question = "Why is Lisinopril a concern in pregnancy?";
    const fromCard = askAnswerEvidenceLinks(question, analysis);
    assert.ok(fromCard.some((link) => /dailymed/i.test(link.url)));
    assert.ok(fromCard.some((link) => /mothertobaby/i.test(link.url)));
    assert.ok(fromCard.some((link) => /medlineplus/i.test(link.url)));
    for (const link of fromCard) {
      assert.doesNotMatch(link.label, /Supporting/i);
    }

    const fromServer = askAnswerEvidenceLinks(question, analysis, [
      {
        source: "FDA DailyMed",
        reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
        section: "Pregnancy",
        document_title: "LISINOPRIL tablet",
        role: "co_source",
      },
      {
        source: "MotherToBaby",
        reference_url: "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
        role: "co_source",
      },
      {
        source: "MedlinePlus",
        reference_url: "https://medlineplus.gov/druginfo/meds/a692051.html",
        role: "co_source",
      },
    ]);
    assert.equal(fromServer.length, 3);
    const formatted = formatAskAnswerEvidence(fromServer.map((link) => ({
      source: link.label.split(" · ")[0],
      reference_url: link.url,
    })));
    assert.ok(formatted.length >= 1);
    for (const link of fromServer) {
      assert.doesNotMatch(link.label, /Supporting/i);
    }
  });

  it("filters answer Source links by question topic on mixed findings", () => {
    const analysis = {
      summary: {
        patient: { pregnant: true, age: 32 },
        medications: [
          { generic_name: "lisinopril" },
          { generic_name: "Penicillin G Potassium" },
        ],
        actions: [
          {
            id: "preg-1",
            priority: "High",
            medication: "Lisinopril",
            category: "pregnancy",
            finding_type: "pregnancy_contraindication",
            action: "Review lisinopril in pregnancy",
            reason: "ACE inhibitors are a concern in pregnancy",
            evidence: [
              {
                source: "MedlinePlus",
                reference_url: "https://medlineplus.gov/druginfo/meds/a692051.html",
              },
              {
                source: "FDA DailyMed",
                section: "Pregnancy",
                reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
              },
              {
                source: "MotherToBaby",
                reference_url: "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
              },
            ],
          },
          {
            id: "allergy-1",
            priority: "Critical",
            medication: "Penicillin G Potassium",
            category: "allergy",
            finding_type: "allergy_conflict",
            action: "Allergy conflict",
            reason: "Penicillin allergy while taking penicillin",
            evidence: [{
              source: "FDA DailyMed SPL",
              section: "contraindications",
              reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=penicillin",
            }],
            supporting_references: [{
              source: "MedlinePlus",
              url: "https://medlineplus.gov/druginfo/meds/a685011.html",
            }],
          },
        ],
        cost: { medication_prices: [] },
        patient_messages: { questions_for_your_doctor: [] },
        data_quality: { missing: [] },
      },
    };

    assert.equal(askQuestionTopic("Why is Lisinopril a concern in pregnancy?"), "reproductive");
    assert.equal(
      askQuestionTopic("What should I know about the allergy concern with Penicillin?"),
      "allergy"
    );

    const pregnancyLinks = askAnswerEvidenceLinks(
      "Why is Lisinopril a concern in pregnancy?",
      analysis
    );
    assert.ok(pregnancyLinks.some((link) => /mothertobaby/i.test(link.url)));
    assert.ok(pregnancyLinks.some((link) => /dailymed/i.test(link.url) && /lisinopril/i.test(link.url)));
    assert.ok(!pregnancyLinks.some((link) => /penicillin/i.test(link.url)));
    assert.ok(!pregnancyLinks.some((link) => /a685011/i.test(link.url)));

    const allergyLinks = askAnswerEvidenceLinks(
      "What should I know about the allergy concern with Penicillin?",
      analysis
    );
    assert.ok(allergyLinks.some((link) => /dailymed/i.test(link.url)));
    assert.ok(allergyLinks.some((link) => /medlineplus/i.test(link.url)));
    assert.ok(!allergyLinks.some((link) => /mothertobaby/i.test(link.url)));
    assert.ok(!allergyLinks.some((link) => /lisinopril/i.test(link.url)));

    // Contaminated server payload still gets topic-filtered.
    const filteredServer = askAnswerEvidenceLinks(
      "What should I know about the allergy concern with Penicillin?",
      analysis,
      [
        {
          source: "FDA DailyMed",
          reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=penicillin",
          section: "Contraindications",
        },
        {
          source: "MotherToBaby",
          reference_url: "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
        },
      ]
    );
    assert.ok(filteredServer.some((link) => /dailymed/i.test(link.url)));
    assert.ok(!filteredServer.some((link) => /mothertobaby/i.test(link.url)));

    assert.deepEqual(
      filterEvidenceLinksForAsk(
        "What should I know about the allergy concern with Penicillin?",
        [{ label: "MotherToBaby", url: "https://mothertobaby.org/fact-sheets/ace-inhibitors/" }]
      ),
      []
    );
  });
});

describe("immediate allergy action + summary ordering", () => {
  it("emits Immediate Action when anaphylaxis and clinician unaware", () => {
    const action = buildImmediateAllergyAction({
      allergies: ["Penicillins (anaphylaxis)"],
      allergyDetails: { reactions: ["Anaphylaxis"] },
      medFollowUps: {
        "Penicillin G Potassium": { allergy_clinician_aware: "No" },
      },
    });
    assert.ok(action);
    assert.equal(action.priority, "Critical");
    assert.equal(action.urgency, "Immediate");
    assert.match(action.plain_language, /anaphylaxis/i);
    assert.equal(action.evidence_domain, "Medication Safety");
    assert.equal(action.evidence_source, "DailyMed");
    assert.ok(action.reference_url);
    assert.match(action.reference_url, /dailymed\.nlm\.nih\.gov/);
    assert.ok(Array.isArray(action.evidence) && action.evidence.length >= 1);
    assert.match(action.evidence[0].reference_url || "", /dailymed/);
  });

  it("copies DailyMed + MedlinePlus provenance from matching allergy finding", () => {
    const action = buildImmediateAllergyAction(
      {
        allergies: ["Sulfa antibiotics"],
        allergyDetails: { reactions: ["Swelling of the face, lips, tongue, or throat"] },
        medFollowUps: {
          "Sulfamethoxazole and Trimethoprim": { allergy_clinician_aware: "No" },
        },
      },
      {
        summary: {
          actions: [{
            finding_type: "allergy_conflict",
            medication: "Sulfamethoxazole and Trimethoprim",
            evidence_domain: "Medication Safety",
            evidence_source: "DailyMed",
            section: "contraindications",
            reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=bactrim",
            evidence: [{
              source: "FDA DailyMed SPL",
              section: "contraindications",
              reference_url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=bactrim",
              role: "primary",
            }],
            supporting_references: [{
              source: "MedlinePlus",
              title: "Sulfamethoxazole and Trimethoprim",
              url: "https://medlineplus.gov/druginfo/meds/a682255.html",
              role: "patient_education",
            }],
            medlineplus_status: "supports",
          }],
        },
      }
    );
    assert.ok(action);
    assert.equal(action.evidence_source, "DailyMed");
    assert.match(action.reference_url, /setid=bactrim/);
    assert.equal(action.supporting_references.length, 1);
    assert.match(action.supporting_references[0].url, /medlineplus/);
  });

  it("enriches analysis and orders cost last among sections", () => {
    const enriched = enrichAnalysisWithIntake(
      {
        summary: {
          actions: [
            {
              id: "cost-1",
              priority: "Low",
              category: "cost",
              medication: "metformin",
              action: "Compare cash prices",
            },
            {
              id: "monitor-1",
              priority: "Medium",
              category: "renal",
              medication: "lisinopril",
              action: "Check creatinine",
              reason: "Kidney dosing",
            },
          ],
          patient_messages: { key_messages: [] },
        },
      },
      {
        allergies: ["Penicillins"],
        allergyDetails: { reactions: ["Anaphylaxis"] },
        medFollowUps: {
          "Penicillin G Potassium": { allergy_clinician_aware: "No" },
        },
        medications: ["Penicillin G Potassium", "lisinopril"],
        allergies_reviewed: true,
        sex: "male",
        labs: {},
      }
    );

    const sections = buildPatientFindingSections(enriched.summary.actions);
    assert.equal(sections[0].id, "immediate");
    assert.ok(sections.some((s) => s.id === "monitoring"));
    const costIndex = sections.findIndex((s) => s.id === "cost");
    if (costIndex >= 0) {
      assert.equal(costIndex, sections.length - 1);
    }
  });

  it("formats severe allergy labels for the engine", () => {
    assert.match(
      formatAllergyLabelWithSeverity("Penicillins", { reactions: ["Anaphylaxis"] }),
      /anaphylaxis/i
    );
  });

  it("reports calm review completeness", () => {
    const completeness = computeReviewCompleteness({
      profile: {
        medications: ["Penicillin G Potassium"],
        allergies_reviewed: true,
        allergies: ["Penicillins"],
        sex: "male",
        labs: {},
        medFollowUps: { "Penicillin G Potassium": { allergy_clinician_aware: "No" } },
      },
      analysis: {
        summary: {
          data_quality: { completeness_pct: 70, missing: [{ domain: "Labs", label: "Creatinine" }] },
        },
      },
    });
    assert.ok(completeness.percent >= 40);
    assert.ok(completeness.checklist.some((item) => item.id === "allergies" && item.complete));
  });
});
