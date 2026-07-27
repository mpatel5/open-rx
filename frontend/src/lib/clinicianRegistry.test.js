import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  archivePatient,
  createPatient,
  createReview,
  deriveWorkflowBucket,
  derivePatientStatus,
  loadRegistry,
  mergePatients,
  PATIENT_ENVIRONMENT,
  PATIENT_STATUS,
  restorePatient,
  REVIEW_STATUS,
  saveRegistry,
  upsertCompletedReview,
} from "./clinicianRegistry.js";

function mockStorage() {
  const store = new Map();
  return {
    getItem: (key) => store.get(key) || null,
    setItem: (key, value) => store.set(key, value),
    removeItem: (key) => store.delete(key),
  };
}

function sampleReport(name = "Jane Doe") {
  return {
    summary: {
      patient: { name, age: 78, sex: "female" },
      medication_count: 2,
      clinical_findings: [{ id: "f1", title: "Interaction", severity: "high" }],
      arbitration: { hard_stop_count: 1, warning_count: 0 },
    },
  };
}

describe("clinicianRegistry", () => {
  it("derives archived status for archived patients", () => {
    const status = derivePatientStatus(
      { id: "p1", status: PATIENT_STATUS.ARCHIVED, archivedAt: "2026-01-01" },
      []
    );
    assert.equal(status, PATIENT_STATUS.ARCHIVED);
  });

  it("derives in_progress bucket when a draft review exists", () => {
    const bucket = deriveWorkflowBucket(
      { id: "p1", status: PATIENT_STATUS.ACTIVE, environment: "production" },
      [{ patientId: "p1", status: REVIEW_STATUS.DRAFT }]
    );
    assert.equal(bucket, "in_progress_reviews");
  });

  it("archives and restores patients with audit trail", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      let registry = loadRegistry();
      const created = createPatient(registry, { displayName: "John Smith" });
      registry = created.registry;
      registry = archivePatient(registry, created.patient.id, {
        reason: "Transferred care",
        actor: "dr.smith@example.com",
      });
      assert.equal(registry.patients[0].status, PATIENT_STATUS.ARCHIVED);
      assert.equal(registry.auditLog[0].action, "patient_archived");

      registry = restorePatient(registry, created.patient.id, { actor: "admin" });
      assert.equal(registry.patients[0].status, PATIENT_STATUS.ACTIVE);
      assert.equal(registry.auditLog[0].action, "patient_restored");
    } finally {
      global.localStorage = original;
    }
  });

  it("merges patients and archives the source record", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      let registry = loadRegistry();
      const source = createPatient(registry, { displayName: "John Smith" });
      registry = source.registry;
      const target = createPatient(registry, { displayName: "John A. Smith" });
      registry = target.registry;
      registry = mergePatients(registry, source.patient.id, target.patient.id, { actor: "admin" });
      const archived = registry.patients.find((item) => item.id === source.patient.id);
      assert.equal(archived.status, PATIENT_STATUS.MERGED);
      assert.equal(archived.mergedIntoPatientId, target.patient.id);
      assert.equal(registry.auditLog[0].action, "patients_merged");
    } finally {
      global.localStorage = original;
    }
  });

  it("stores completed reviews as immutable snapshots", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      let registry = loadRegistry();
      registry = upsertCompletedReview(registry, {
        id: "review-1",
        name: "Jane Doe",
        report: sampleReport(),
        intakeProfile: { medications: ["warfarin"] },
      });
      saveRegistry(registry);
      const loaded = loadRegistry();
      assert.equal(loaded.reviews.length, 1);
      assert.equal(loaded.reviews[0].status, REVIEW_STATUS.COMPLETED);
      assert.equal(loaded.reviews[0].readOnly, true);
      assert.equal(loaded.patients[0].displayName, "Jane Doe");
    } finally {
      global.localStorage = original;
    }
  });

  it("creates draft reviews linked to patients", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      let registry = loadRegistry();
      const { registry: withPatient, patient } = createPatient(registry, {
        displayName: "New patient",
        environment: PATIENT_ENVIRONMENT.PRODUCTION,
      });
      const { registry: withReview, review } = createReview(withPatient, {
        patientId: patient.id,
        status: REVIEW_STATUS.DRAFT,
        intakeStep: "medications",
      });
      assert.equal(review.status, REVIEW_STATUS.DRAFT);
      assert.equal(withReview.patients.find((item) => item.id === patient.id).status, PATIENT_STATUS.ACTIVE);
    } finally {
      global.localStorage = original;
    }
  });
});
