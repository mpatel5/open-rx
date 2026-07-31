import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildPatientCase,
  compactMessagesForPatientCaseSave,
  deletePatientCase,
  isPatientCaseOpenable,
  loadPatientCases,
  patientCaseDefaultName,
  upsertPatientCase,
} from "./patientCases.js";

describe("patientCases", () => {
  it("builds a saved review entry", () => {
    const analysis = {
      summary: {
        patient: { name: "Jane Doe", age: 65 },
        medication_count: 3,
        risk: { display: "LOW RISK" },
      },
      result: {},
    };
    const profile = { medications: ["metformin", "lisinopril"] };
    const entry = buildPatientCase({
      id: "review-1",
      name: "My diabetes meds",
      analysis,
      intakeProfile: profile,
      helpIntent: "review_all",
      findingsVariant: "full",
    });
    assert.equal(entry.id, "review-1");
    assert.equal(entry.name, "My diabetes meds");
    assert.equal(entry.helpIntent, "review_all");
    assert.equal(entry.medCount, 3);
    assert.equal(entry.sessionType, "analysis");
    assert.ok(entry.report);
  });

  it("builds a saved Q&A session entry", () => {
    const messages = [
      { id: "welcome", role: "system", text: "How can I help you today?" },
      { id: "u1", role: "user", text: "I have questions about a medication" },
      {
        id: "a1",
        role: "system",
        kind: "ask_answer",
        text: "Lisinopril may cause a dry cough.",
        evidence: [],
      },
    ];
    const entry = buildPatientCase({
      id: "qa-1",
      helpIntent: "questions",
      sessionType: "qa",
      messages,
      qaMeta: { medication: "lisinopril" },
      intakeProfile: { medications: ["lisinopril"] },
    });
    assert.equal(entry.sessionType, "qa");
    assert.equal(entry.name, "Medication question · lisinopril");
    assert.equal(entry.medCount, 1);
    assert.equal(entry.report, null);
    assert.ok(entry.messages.some((message) => message.kind === "ask_answer"));
    assert.equal(isPatientCaseOpenable(entry), true);
  });

  it("compacts Q&A messages to a restorable thread", () => {
    const messages = [
      { id: "welcome", role: "system", text: "How can I help you today?" },
      { id: "u1", role: "user", text: "I have questions about a medication" },
      { id: "form", role: "system", kind: "intake_form", formIntent: "questions" },
      {
        id: "a1",
        role: "system",
        kind: "ask_answer",
        text: "Lisinopril may cause a dry cough.",
        evidence: [{ url: "https://example.com", label: "MedlinePlus" }],
      },
    ];
    const compacted = compactMessagesForPatientCaseSave(messages);
    assert.equal(compacted.length, 3);
    assert.equal(compacted[compacted.length - 1].kind, "ask_answer");
  });

  it("derives default names from help intent and medication", () => {
    assert.equal(
      patientCaseDefaultName({ helpIntent: "side_effect", medication: "Mavik" }),
      "Side effect question · Mavik"
    );
    assert.equal(
      patientCaseDefaultName({ helpIntent: "lower_cost" }),
      "Lower-cost options"
    );
  });

  it("upserts and deletes reviews by id", () => {
    const original = global.localStorage;
    const store = new Map();
    global.localStorage = {
      getItem: (key) => store.get(key) || null,
      setItem: (key, value) => store.set(key, value),
      removeItem: (key) => store.delete(key),
    };
    try {
      const first = upsertPatientCase(buildPatientCase({
        id: "review-1",
        analysis: { summary: { medication_count: 2 } },
        intakeProfile: { medications: ["aspirin"] },
      }));
      assert.equal(first.saved, true);
      const second = upsertPatientCase(buildPatientCase({
        id: "review-2",
        analysis: { summary: { medication_count: 1 } },
        intakeProfile: { medications: ["warfarin"] },
      }));
      assert.equal(second.saved, true);
      const cases = deletePatientCase("review-1");
      assert.deepEqual(cases.map((item) => item.id), ["review-2"]);
      assert.deepEqual(loadPatientCases().map((item) => item.id), ["review-2"]);
    } finally {
      global.localStorage = original;
    }
  });
});
