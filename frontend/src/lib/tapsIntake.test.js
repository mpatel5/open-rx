import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  emptyReviewForm,
  visibleReviewCards,
} from "./reviewIntakeForm.js";
import {
  appendTapsAnswerRow,
  attachTapsIntakeToAnalysis,
  countMedicationSafetyMatches,
  isTapsTextQuestion,
  medicationSafetyContextForTaps,
  tapsIntakeProgressLabel,
  tapsIntakeProgressPercent,
  tapsIntroCardId,
  tapsMonotonicProgressPercent,
  tapsProgressMetaFromNext,
  tapsQuestionCardKey,
  tapsScreeningCardId,
} from "./tapsIntake.js";

const BASE = {
  ...emptyReviewForm(["oxycodone", "alprazolam", "cyclobenzaprine", "zolpidem"]),
  medsConfirmed: true,
  age: 34,
  sex: "male",
  allergiesReviewed: true,
};

describe("tapsIntake eligibility", () => {
  it("detects CNS medication-safety context without scoring", () => {
    assert.equal(countMedicationSafetyMatches(BASE.medications), 4);
    assert.equal(medicationSafetyContextForTaps(BASE.medications), true);
    assert.equal(medicationSafetyContextForTaps(["Warfarin", "Metformin"]), false);
  });
});

describe("TAPS cards in visibleReviewCards", () => {
  it("omits TAPS from the default take (Medication Abuse Alert path)", () => {
    const form = { ...BASE, tapsEligibility: true, tapsStatus: "offered" };
    const cards = visibleReviewCards(form, { followUpQueue: [], labPanels: [] });
    assert.equal(cards.at(-1).id, "submit");
    assert.ok(!cards.some((card) => String(card.id).startsWith("taps")));
  });

  it("skips TAPS when eligibility is false", () => {
    const form = { ...BASE, tapsEligibility: false };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, "submit");
    assert.ok(!cards.some((card) => String(card.id).startsWith("taps")));
  });

  it("shows intro when eligible and offered", () => {
    const form = { ...BASE, tapsEligibility: true, tapsStatus: "offered" };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, tapsIntroCardId());
  });

  it("shows one screening card while in progress with prior answers", () => {
    const form = {
      ...BASE,
      tapsEligibility: true,
      tapsStatus: "in_progress",
      tapsAnsweredRows: [
        { questionId: "taps1_tobacco", prompt: "Tobacco?", display: "Never" },
      ],
      tapsPendingCount: 3,
      tapsVisibleTotal: 4,
      tapsCurrentItems: [
        {
          question_id: "taps1_alcohol",
          prompt: "Alcohol?",
          answer_options: [{ value: "never", label: "Never" }],
        },
      ],
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, tapsScreeningCardId());
    assert.equal(cards.at(-1).tapsAnsweredRows.length, 1);
    assert.equal(cards.at(-1).tapsQuestion.question_id, "taps1_alcohol");
  });

  it("advances to submit after skip and keeps skipped card", () => {
    const form = {
      ...BASE,
      tapsEligibility: true,
      tapsStatus: "skipped",
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, "submit");
    assert.equal(cards.at(-2).id, tapsScreeningCardId());
    assert.equal(cards.at(-2).tapsSkipped, true);
  });

  it("keeps completed screening card expandable before submit", () => {
    const form = {
      ...BASE,
      tapsEligibility: true,
      tapsStatus: "completed",
      tapsAnsweredRows: [
        { questionId: "taps1_tobacco", prompt: "Tobacco?", display: "Daily" },
      ],
      tapsResult: { instrument_id: "inst_nida_taps_v1", session_id: "sess-1" },
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, "submit");
    assert.equal(cards.at(-2).id, tapsScreeningCardId());
    assert.equal(cards.at(-2).complete, true);
    assert.equal(cards.at(-2).tapsAnsweredRows[0].display, "Daily");
  });

  it("shows confirm (not endless loading) when in progress with no items", () => {
    const form = {
      ...BASE,
      tapsEligibility: true,
      tapsStatus: "in_progress",
      tapsCurrentItems: [],
      tapsReadyToComplete: false,
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, "taps_confirm");
  });

  it("shows confirm card when ready to complete", () => {
    const form = {
      ...BASE,
      tapsEligibility: true,
      tapsStatus: "in_progress",
      tapsReadyToComplete: true,
      tapsCurrentItems: [],
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      includeTapsIntake: true,
    });
    assert.equal(cards.at(-1).id, "taps_confirm");
  });
});

describe("taps progress helpers", () => {
  it("moves percent forward without dropping when totals grow", () => {
    const start = tapsIntakeProgressPercent({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [],
      tapsPendingCount: 4,
      tapsVisibleTotal: 4,
    });
    const mid = tapsIntakeProgressPercent({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [{ questionId: "a" }, { questionId: "b" }],
      tapsPendingCount: 10,
      tapsVisibleTotal: 12,
    });
    const later = tapsIntakeProgressPercent({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [{ questionId: "a" }, { questionId: "b" }, { questionId: "c" }],
      tapsPendingCount: 20,
      tapsVisibleTotal: 23,
    });
    const done = tapsIntakeProgressPercent({
      tapsStatus: "completed",
      tapsAnsweredRows: [{}, {}, {}, {}],
    });
    assert.ok(mid >= start);
    assert.ok(later >= mid);
    assert.ok(done >= later);
    assert.match(tapsIntakeProgressLabel({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [{ questionId: "a" }],
      tapsPendingCount: 3,
      tapsVisibleTotal: 4,
    }), /3 left/);
  });

  it("keeps a monotonic floor while branching expands the question set", () => {
    const early = tapsMonotonicProgressPercent({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [{ questionId: "a" }, { questionId: "b" }, { questionId: "c" }],
      tapsPendingCount: 1,
      tapsVisibleTotal: 4,
    }, 0);
    const afterBranch = tapsMonotonicProgressPercent({
      tapsStatus: "in_progress",
      tapsAnsweredRows: [{ questionId: "a" }, { questionId: "b" }, { questionId: "c" }],
      tapsPendingCount: 15,
      tapsVisibleTotal: 18,
    }, early);
    assert.ok(afterBranch >= early);
  });

  it("records answer labels for expand summary", () => {
    const rows = appendTapsAnswerRow([], {
      question_id: "taps1_tobacco",
      prompt: "Tobacco?",
      answer_options: [{ value: "never", label: "Never" }],
    }, "never");
    assert.deepEqual(rows, [{
      questionId: "taps1_tobacco",
      prompt: "Tobacco?",
      value: "never",
      display: "Never",
    }]);
    assert.equal(tapsProgressMetaFromNext({
      pending_count: 2,
      items: [{}, {}],
      visible_question_ids: ["a", "b", "c"],
    }, 1).tapsVisibleTotal, 3);
    assert.equal(tapsQuestionCardKey("x"), "taps:x");
  });

  it("detects free-text other-drug follow-up", () => {
    assert.equal(isTapsTextQuestion({
      question_id: "taps2_other_recreational_drugs_used",
      prompt: "In the PAST 3 MONTHS, what were the other drug(s) you used?",
      presentation: { input_type: "text", comments_label: "Comments:" },
      answer_options: [],
    }), true);
    assert.equal(isTapsTextQuestion({
      question_id: "taps2_tobacco_gate",
      answer_options: [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }],
    }), false);
    const rows = appendTapsAnswerRow([], {
      question_id: "taps2_other_recreational_drugs_used",
      prompt: "Other drugs?",
      presentation: { input_type: "text" },
      answer_options: [],
    }, "ecstasy");
    assert.equal(rows[0].display, "ecstasy");
  });
});

describe("attachTapsIntakeToAnalysis", () => {
  it("attaches completed screening result and hides start offer", () => {
    const analysis = {
      summary: { actions: [] },
      result: {
        substance_related_risk_report: {
          screening_options: [
            {
              instrument_id: "inst_nida_taps_v1",
              offered: true,
              optional_screening_available: true,
            },
          ],
          screening_results: [],
        },
        patient_report: {
          substance_related_risk: {
            optional_screening_available: true,
            additional_tools: [
              {
                instrument_id: "inst_nida_taps_v1",
                offered: true,
                optional_screening_available: true,
              },
            ],
            screening_results: [],
          },
        },
      },
    };
    const result = {
      instrument_id: "inst_nida_taps_v1",
      session_id: "sess-1",
      patient_title: "Screening completed",
      interpretation: {
        by_dimension: {
          alcohol: { dimension_id: "alcohol", label: "Higher Risk", score: 3 },
        },
      },
    };
    const next = attachTapsIntakeToAnalysis(analysis, {
      tapsStatus: "completed",
      tapsResult: result,
    });
    assert.equal(next.result.substance_related_risk_report.intake_taps_handled, true);
    assert.equal(
      next.result.substance_related_risk_report.screening_results[0].session_id,
      "sess-1",
    );
    assert.equal(
      next.result.substance_related_risk_report.screening_options[0].offered,
      false,
    );
    assert.equal(
      next.result.patient_report.substance_related_risk.screening_results[0].session_id,
      "sess-1",
    );
  });

  it("marks skipped intake as handled without inventing a result", () => {
    const analysis = {
      summary: {},
      result: {
        substance_related_risk_report: { screening_options: [], screening_results: [] },
        patient_report: { substance_related_risk: {} },
      },
    };
    const next = attachTapsIntakeToAnalysis(analysis, { tapsStatus: "skipped" });
    assert.equal(next.result.substance_related_risk_report.intake_taps_handled, true);
    assert.deepEqual(next.result.substance_related_risk_report.screening_results, []);
  });
});
