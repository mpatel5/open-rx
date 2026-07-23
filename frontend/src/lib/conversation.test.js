import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  FORM_NOTICE_KIND,
  createFormNotice,
  insertMessageAfterIntake,
  intakeBlockEndIndex,
} from "./conversation.js";

describe("conversation message ordering", () => {
  const form = { id: "form", kind: "review_form" };
  const notice = { id: "notice", kind: FORM_NOTICE_KIND, text: "Filled in meds" };
  const analysis = { id: "analysis", analysis: {} };

  it("keeps form notices directly after the intake form", () => {
    const messages = [form, analysis, notice];
    const end = intakeBlockEndIndex(messages, {
      anchor: (item) => item.kind === "review_form",
    });
    assert.equal(end, 1);
  });

  it("inserts analysis after form notices", () => {
    const messages = [form, notice];
    const next = insertMessageAfterIntake(messages, analysis, {
      anchor: (item) => item.kind === "review_form",
    });
    assert.deepEqual(next.map((item) => item.id), ["form", "notice", "analysis"]);
  });

  it("appends new form notices after existing ones", () => {
    const messages = [form, notice];
    const next = insertMessageAfterIntake(messages, createFormNotice("More details"), {
      anchor: (item) => item.kind === "review_form",
    });
    assert.equal(next.length, 3);
    assert.equal(next[1].kind, FORM_NOTICE_KIND);
    assert.equal(next[2].kind, FORM_NOTICE_KIND);
  });
});
