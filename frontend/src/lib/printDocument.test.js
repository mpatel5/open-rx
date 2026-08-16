import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

describe("clinician print surfaces", () => {
  it("exposes print helper and note/findings print hooks", () => {
    const helper = readFileSync(join(root, "lib/printDocument.js"), "utf8");
    assert.match(helper, /export function printWithBodyClass/);

    const note = readFileSync(join(root, "screens/NoteBuilder.jsx"), "utf8");
    assert.match(note, /print-clinician-note/);
    assert.match(note, /Print/);
    assert.match(note, /note-editor-print/);

    const cmc = readFileSync(join(root, "screens/ClinicalMissionControl.jsx"), "utf8");
    assert.match(cmc, /print-clinician-findings/);
    assert.match(cmc, /cmc-report-print-root/);

    const findings = readFileSync(join(root, "screens/ClinicianReport.jsx"), "utf8");
    assert.match(findings, /printWithBodyClass/);
    assert.match(findings, /clinician-findings-print-root/);

    const css = readFileSync(join(root, "styles/patient-polish.css"), "utf8");
    assert.match(css, /body\.print-clinician-note/);
    assert.match(css, /body\.print-clinician-findings/);
    assert.match(css, /\.cmc-finding-panel\[hidden\]/);
    assert.doesNotMatch(helper, /setTimeout\(cleanup/);
    assert.match(helper, /afterprint/);
    assert.doesNotMatch(helper, /matchMedia/);
  });
});
