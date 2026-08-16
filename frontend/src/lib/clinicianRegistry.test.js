import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  archivePatient,
  buildCaseEntryFromReview,
  createPatient,
  createReview,
  deletePatientRecord,
  deriveWorkflowBucket,
  derivePatientStatus,
  getPatient,
  loadRegistry,
  mergePatients,
  PATIENT_ENVIRONMENT,
  PATIENT_STATUS,
  renameCompletedCase,
  restorePatient,
  mergeRegistryPatientNames,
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

  it("only deletes patients that are already archived", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      let registry = loadRegistry();
      const created = createPatient(registry, { displayName: "Keep me" });
      registry = created.registry;
      const stillThere = deletePatientRecord(registry, created.patient.id);
      assert.equal(stillThere.patients.length, 1);

      registry = archivePatient(registry, created.patient.id, {
        reason: "Test complete",
        actor: "dr.smith@example.com",
      });
      registry = deletePatientRecord(registry, created.patient.id);
      assert.equal(registry.patients.length, 0);
      assert.equal(registry.auditLog[0].action, "patient_deleted");
    } finally {
      global.localStorage = original;
    }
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

  it("does not rename New patient to a medication auto-label on complete", () => {
    let registry = {
      version: 3,
      patients: [{
        id: "patient-1",
        displayName: "New patient",
        status: PATIENT_STATUS.ACTIVE,
      }],
      reviews: [{
        id: "review-1",
        patientId: "patient-1",
        status: REVIEW_STATUS.DRAFT,
        intakeProfile: { medications: ["Librax"] },
      }],
      auditLog: [],
    };
    registry = upsertCompletedReview(registry, {
      id: "review-1",
      name: "Librax",
      report: {
        summary: {
          patient: { name: "Unknown patient", age: 55, sex: "male" },
          clinical_findings: [{ id: "f1", title: "Finding" }],
        },
      },
      intakeProfile: { medications: ["Librax"] },
    });
    assert.equal(getPatient(registry, "patient-1").displayName, "New patient");
  });

  it("renameCompletedCase updates display name when patient record is missing", () => {
    const review = {
      id: "review-1",
      patientId: "patient-1",
      status: REVIEW_STATUS.COMPLETED,
      report: sampleReport("Mary Smith"),
      intakeProfile: { medications: ["warfarin"], age: 78, sex: "female" },
      savedAt: "2026-01-01T00:00:00.000Z",
      completedAt: "2026-01-01T00:00:00.000Z",
    };
    const registry = renameCompletedCase(
      { version: 3, patients: [], reviews: [review], auditLog: [] },
      { reviewId: "review-1", name: "Mary Smith · warfarin polypharmacy" },
    );
    const patient = getPatient(registry, "patient-1");
    assert.equal(patient.displayName, "Mary Smith · warfarin polypharmacy");
    const caseEntry = buildCaseEntryFromReview(registry, "review-1");
    assert.equal(caseEntry.name, "Mary Smith · warfarin polypharmacy");
  });

  it("renameCompletedCase updates display name when review id is missing from registry", () => {
    const registry = renameCompletedCase(
      { version: 3, patients: [{ id: "patient-1", displayName: "New patient", status: PATIENT_STATUS.ACTIVE }], reviews: [], auditLog: [] },
      { reviewId: null, patientId: "patient-1", name: "Renamed patient" },
    );
    assert.equal(getPatient(registry, "patient-1").displayName, "Renamed patient");
  });

  it("mergeRegistryPatientNames keeps a newer local display name", () => {
    const serverRegistry = {
      version: 3,
      patients: [{
        id: "patient-1",
        displayName: "New patient",
        status: PATIENT_STATUS.ACTIVE,
        updatedAt: "2026-01-01T00:00:00.000Z",
      }],
      reviews: [],
      auditLog: [],
    };
    const localRegistry = {
      version: 3,
      patients: [{
        id: "patient-1",
        displayName: "Mary Smith · warfarin polypharmacy",
        status: PATIENT_STATUS.ACTIVE,
        updatedAt: "2026-01-02T00:00:00.000Z",
      }],
      reviews: [],
      auditLog: [],
    };
    const merged = mergeRegistryPatientNames(serverRegistry, localRegistry);
    assert.equal(getPatient(merged, "patient-1").displayName, "Mary Smith · warfarin polypharmacy");
  });
});
