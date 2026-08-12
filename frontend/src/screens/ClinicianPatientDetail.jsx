import { useState } from "react";
import ClinicianNavRail from "../components/clinical/ClinicianNavRail";
import ArchivePatientDialog from "../components/clinical/ArchivePatientDialog";
import {
  PATIENT_STATUS,
  PATIENT_STATUS_LABELS,
  REVIEW_STATUS,
  REVIEW_STATUS_LABELS,
  listReviewsForPatient,
} from "../lib/clinicianRegistry";
import { formatReviewHistoryLine } from "../lib/clinicianRegistryPanel";
import { formatPanelTimestamp } from "../lib/clinicianPatientPanel";
import MergePatientPicker from "../components/clinical/MergePatientPicker";
import "../styles/clinical-mission-control.css";

export default function ClinicianPatientDetail({
  patient,
  registry,
  clinicianName = null,
  onNavigate,
  onOpenReview,
  onArchivePatient,
  onRestorePatient,
  onDeletePatient,
  onMergePatients,
  onStartFollowUpReview,
  onResumeDraft,
  mergeCandidates = [],
}) {
  const [showArchiveDialog, setShowArchiveDialog] = useState(false);
  const [showMergePicker, setShowMergePicker] = useState(false);

  if (!patient) {
    return (
      <div className="cmc-shell cmc-shell--panel">
        <ClinicianNavRail activeId="patients" title="Patient" onNavigate={onNavigate} />
        <main className="cmc-workspace cmc-panel-home">
          <p className="muted">Patient not found.</p>
        </main>
      </div>
    );
  }

  const reviews = listReviewsForPatient(registry, patient.id, { includeArchived: true });
  const isArchived = [PATIENT_STATUS.ARCHIVED, PATIENT_STATUS.MERGED, PATIENT_STATUS.DECEASED, PATIENT_STATUS.TRANSFERRED]
    .includes(patient.status);
  const canDelete = patient.status === PATIENT_STATUS.ARCHIVED;
  const latestReview = patient.latestReview || reviews.find((review) => review.status === REVIEW_STATUS.COMPLETED);

  return (
    <div className="cmc-shell cmc-shell--panel">
      <ClinicianNavRail activeId="patients" title="Patient record" onNavigate={onNavigate} />
      <main className="cmc-workspace cmc-panel-home">
        <header className="cmc-panel-header cmc-dashboard-header">
          <div>
            <p className="cmc-nav-kicker">Patient record</p>
            <h1 className="cmc-patient-name">{patient.displayName}</h1>
            <p className="muted">
              Patient status: {PATIENT_STATUS_LABELS[patient.status] || patient.status}
              {latestReview ? ` · Latest review: ${REVIEW_STATUS_LABELS[latestReview.status] || latestReview.status}` : ""}
              {patient.environment ? ` · ${patient.environment}` : ""}
            </p>
            {latestReview?.completedAt && (
              <p className="muted">Last reviewed: {formatPanelTimestamp(latestReview.completedAt)}</p>
            )}
          </div>
          <div className="cmc-dashboard-header-side">
            {clinicianName && <p className="cmc-dashboard-clinician">Assigned: {clinicianName}</p>}
            {isArchived ? (
              <div className="cmc-save-case-actions">
                <button type="button" className="primary-button" onClick={() => onRestorePatient?.(patient.id)}>
                  Restore
                </button>
                {canDelete && (
                  <button
                    type="button"
                    className="secondary-button cmc-save-case-delete"
                    onClick={() => onDeletePatient?.(patient.id)}
                  >
                    Delete permanently
                  </button>
                )}
              </div>
            ) : (
              <button type="button" className="secondary-button" onClick={() => setShowArchiveDialog(true)}>
                Archive patient
              </button>
            )}
          </div>
        </header>

        {patient.status === PATIENT_STATUS.MERGED && patient.mergedIntoPatientId && (
          <section className="cmc-panel-section cmc-merge-banner">
            <p className="muted">
              This record was merged into {patient.mergedIntoDisplayName || patient.mergedIntoPatientId}
              {patient.archivedAt ? ` on ${formatPanelTimestamp(patient.archivedAt)}` : ""}.
            </p>
          </section>
        )}

        {isArchived && patient.status !== PATIENT_STATUS.MERGED && (
          <section className="cmc-panel-section">
            <h2 className="cmc-section-title">Archived</h2>
            <p className="muted">
              Archived {formatPanelTimestamp(patient.archivedAt)} · {patient.archiveReason || "No reason recorded"}
              {canDelete ? " · You can restore this record or delete it permanently." : ""}
            </p>
          </section>
        )}

        <section className="cmc-panel-section" aria-labelledby="cmc-reviews-title">
          <h2 id="cmc-reviews-title" className="cmc-section-title">Medication reviews</h2>
          <p className="muted">Immutable snapshots — reviews are never overwritten.</p>
          {reviews.length === 0 ? (
            <div className="cmc-panel-empty"><p>No reviews yet.</p></div>
          ) : (
            <div className="cmc-review-history">
              {reviews.map((review) => {
                const line = formatReviewHistoryLine(review);
                return (
                  <article key={review.id} className="cmc-review-history-card">
                    <div>
                      <p className="cmc-panel-row-title">{line.date}</p>
                      <p className="cmc-panel-row-meta">
                        {REVIEW_STATUS_LABELS[review.status]} · {line.version}
                      </p>
                      <p className="cmc-panel-row-diagnoses">{line.note}</p>
                    </div>
                    {review.report && review.status === REVIEW_STATUS.COMPLETED && (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => onStartFollowUpReview?.(review.id)}
                      >
                        Start follow-up review
                      </button>
                    )}
                    {[REVIEW_STATUS.DRAFT, REVIEW_STATUS.RUNNING_ANALYSIS].includes(review.status) && (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => onResumeDraft?.({
                          id: review.id,
                          label: patient.displayName,
                          intakeStep: review.intakeStep || "describe_patient",
                          initialProfile: review.intakeProfile || null,
                          workspace: review.workspace || null,
                        })}
                      >
                        Resume draft
                      </button>
                    )}
                    {review.report && (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => onOpenReview?.(review.id)}
                      >
                        {review.readOnly ? "View" : "Continue"}
                      </button>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {!isArchived && onMergePatients && (
          <section className="cmc-panel-section">
            <h2 className="cmc-section-title">Duplicate patients</h2>
            <p className="muted">Merge instead of delete — audit trail is preserved.</p>
            <button type="button" className="secondary-button" onClick={() => setShowMergePicker(true)}>
              Merge patients
            </button>
          </section>
        )}
      </main>

      {showMergePicker && (
        <MergePatientPicker
          sourcePatient={patient}
          candidates={mergeCandidates.filter((item) => item.id !== patient.id)}
          onCancel={() => setShowMergePicker(false)}
          onConfirm={(targetPatientId) => {
            setShowMergePicker(false);
            onMergePatients?.(patient.id, targetPatientId);
          }}
        />
      )}

      {showArchiveDialog && (
        <ArchivePatientDialog
          patientName={patient.displayName}
          onCancel={() => setShowArchiveDialog(false)}
          onConfirm={(reason) => {
            setShowArchiveDialog(false);
            onArchivePatient?.(patient.id, reason);
          }}
        />
      )}
    </div>
  );
}
