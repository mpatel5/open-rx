import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  createTask,
  loadClinicianWorkspace,
  openTasks,
  recordFindingDisposition,
} from "./clinicianWorkspace.js";
import { buildSparcDemoCase, ensureSparcDemoCase } from "./sparcDemoCase.js";

describe("clinicianWorkspace", () => {
  it("persists tasks and inbox updates for finding dispositions", () => {
    let workspace = loadClinicianWorkspace("demo@openrx.local");
    workspace = recordFindingDisposition({
      workspace,
      caseId: "case-1",
      patientName: "John Smith",
      finding: {
        id: "finding-1",
        title: "Add SGLT2 inhibitor",
        recommendation: "Start empagliflozin when eGFR allows.",
        severity: "medium",
      },
      status: "accepted",
    });

    assert.equal(openTasks(workspace).length, 1);
    assert.ok(workspace.inbox.length >= 1);
    assert.equal(workspace.dispositions["case-1"]["finding-1"], "accepted");
  });

  it("creates standalone tasks", () => {
    const workspace = createTask(loadClinicianWorkspace("task-test@openrx.local"), {
      id: "task-1",
      title: "Repeat potassium",
      patientName: "John Smith",
      status: "open",
    });
    assert.equal(openTasks(workspace).length, 1);
  });
});

describe("sparcDemoCase", () => {
  it("seeds the John Smith demo case once", () => {
    const demo = buildSparcDemoCase();
    assert.equal(demo.report.summary.patient.name, "John Smith");
    assert.ok(demo.report.summary.executive_summary.clinical_narrative.includes("SGLT2"));

    const seeded = ensureSparcDemoCase([], { showDemoPatient: true });
    assert.equal(seeded.length, 1);
    const again = ensureSparcDemoCase(seeded, { showDemoPatient: true });
    assert.equal(again.length, 1);
  });
});
