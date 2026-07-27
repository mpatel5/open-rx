import { useEffect, useRef, useState } from "react";
import {
  fetchKnowledgeSourceDetail,
  replaceKnowledgeSourcePdf,
  resolveSourceOpenUrl,
  verifyKnowledgeSource,
} from "../../lib/knowledgeManagementApi";

function StatusBadge({ status }) {
  const label = {
    verified: "Verified",
    needs_review: "Needs Review",
    invalid: "Invalid",
    missing: "Missing",
  }[status] || status;
  return <span className={`km-badge ${status}`}>{label}</span>;
}

export default function SourceVerificationDrawer({
  sourceId,
  mode = "verify",
  canReview,
  onClose,
  onUpdated,
  onPreviewPdf,
}) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [replaceUrl, setReplaceUrl] = useState("");
  const [reason, setReason] = useState("");
  const [replacePdfFile, setReplacePdfFile] = useState(null);
  const [reextractUrl, setReextractUrl] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const editSectionRef = useRef(null);
  const replacePdfSectionRef = useRef(null);
  const evidenceSectionRef = useRef(null);
  const snapshotsSectionRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchKnowledgeSourceDetail(sourceId)
      .then((payload) => {
        if (!cancelled) {
          setDetail(payload);
          setReplaceUrl(payload.originalSourceUrl || "");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sourceId]);

  useEffect(() => {
    if (!detail || loading) return;
    const target =
      mode === "edit"
        ? editSectionRef.current
        : mode === "replace_pdf"
          ? replacePdfSectionRef.current
          : mode === "evidence"
            ? evidenceSectionRef.current
            : mode === "snapshots"
              ? snapshotsSectionRef.current
              : null;
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    if (mode === "edit" && editSectionRef.current) {
      const input = editSectionRef.current.querySelector("input");
      input?.focus();
    }
    if (mode === "replace_pdf" && replacePdfSectionRef.current) {
      const input = replacePdfSectionRef.current.querySelector('input[type="file"]');
      input?.focus();
    }
  }, [detail, loading, mode]);

  async function runReplacePdf() {
    if (!replacePdfFile) {
      setError("Choose a PDF file to upload.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const payload = await replaceKnowledgeSourcePdf(sourceId, {
        file: replacePdfFile,
        reason,
        reextractUrl,
      });
      setDetail(payload);
      setReplacePdfFile(null);
      setReplaceUrl(payload.originalSourceUrl || "");
      onUpdated?.(payload);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function runAction(action) {
    setSubmitting(true);
    setError(null);
    try {
      const payload = await verifyKnowledgeSource(sourceId, {
        action,
        new_original_source_url: action === "replace_and_verify" ? replaceUrl : undefined,
        reason: reason || undefined,
        source_url_method: action === "replace_and_verify" ? "manual_entry" : undefined,
      });
      setDetail(payload);
      onUpdated?.(payload);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  const openUrl = detail ? resolveSourceOpenUrl(detail) : null;
  const hasPdf = Boolean(detail?.localPdf);
  const evidenceItems = detail?.evidenceItems || [];
  const snapshotIds = detail?.snapshotIds || [];

  return (
    <div className="km-drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        className="km-drawer"
        role="dialog"
        aria-label="Source verification review"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="km-drawer-toolbar">
          <button className="km-button" type="button" onClick={onClose}>
            Close
          </button>
          <div className="km-drawer-toolbar-actions">
            {openUrl && (
              <a className="km-button" href={openUrl} target="_blank" rel="noreferrer">
                Open source
              </a>
            )}
            {hasPdf && (
              <button
                className="km-button"
                type="button"
                onClick={() => onPreviewPdf?.(detail)}
              >
                View PDF
              </button>
            )}
          </div>
        </div>
        {loading && <p className="km-muted">Loading source…</p>}
        {error && <p className="km-muted">{error}</p>}
        {detail && (
          <>
            <h2>
              {mode === "edit"
                ? "Edit Source URL"
                : mode === "replace_pdf"
                  ? "Replace Source PDF"
                : mode === "evidence"
                  ? "Source Evidence"
                  : mode === "snapshots"
                    ? "Source Snapshots"
                    : "Verify Source URL"}
            </h2>
            <StatusBadge status={detail.verificationStatus} />

            <div className="km-field-grid">
              <Field label="Source ID" value={detail.sourceId} />
              <Field label="Document title" value={detail.documentTitle} />
              <Field label="Organization" value={detail.organization || "—"} />
              <Field label="Version / year" value={detail.version || "—"} />
              <Field label="Current originalSourceUrl" value={detail.originalSourceUrl || "—"} isUrl />
              <Field label="DOI" value={detail.doi || "—"} />
              <Field label="URL method" value={detail.urlMethodLabel} />
              <Field label="PDF extraction page" value={detail.pdfExtractionPage || "—"} />
              <Field label="Extraction context" value={detail.extractionContext || "—"} />
              <Field label="Local PDF" value={detail.localPdf || "—"} />
              <Field label="Navigation URL" value={detail.navigationUrl || "—"} isUrl />
              <Field label="Evidence items" value={String(detail.evidenceCount || 0)} />
            </div>

            <section ref={snapshotsSectionRef} className="km-drawer-section">
              <h3>Snapshots</h3>
              {snapshotIds.length > 0 ? (
                <ul className="km-list">
                  {snapshotIds.map((snapshotId) => (
                    <li key={snapshotId}>{snapshotId}</li>
                  ))}
                </ul>
              ) : (
                <p className="km-muted">No snapshots reference this source yet.</p>
              )}
            </section>

            <section ref={evidenceSectionRef} className="km-drawer-section">
              <h3>Evidence</h3>
              {evidenceItems.length > 0 ? (
                <ul className="km-list">
                  {evidenceItems.map((item) => (
                    <li key={`${item.snapshotId}-${item.evidenceId}`}>
                      <strong>{item.sourceTitle || item.evidenceId}</strong>
                      <div className="km-muted">
                        Snapshot {item.snapshotId}
                        {item.criterionId ? ` · ${item.criterionId}` : ""}
                      </div>
                      <div className="km-muted">{item.relativePath}</div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="km-muted">No snapshot evidence files reference this source yet.</p>
              )}
            </section>

            {canReview && hasPdf && (
              <section ref={replacePdfSectionRef} className="km-drawer-section">
                <h3>Replace PDF</h3>
                <p className="km-muted">
                  Upload a corrected PDF to re-ingest the source. Verification resets to Needs Review.
                </p>
                <label className="km-field">
                  <span className="label">New PDF file</span>
                  <input
                    className="km-input"
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={(event) => setReplacePdfFile(event.target.files?.[0] || null)}
                  />
                </label>
                <label className="km-field km-checkbox">
                  <input
                    type="checkbox"
                    checked={reextractUrl}
                    onChange={(event) => setReextractUrl(event.target.checked)}
                  />
                  <span>Re-extract publication URL from PDF</span>
                </label>
                <div className="km-drawer-actions">
                  <button
                    className="km-button primary"
                    type="button"
                    disabled={submitting || !replacePdfFile}
                    onClick={runReplacePdf}
                  >
                    Replace PDF
                  </button>
                </div>
              </section>
            )}

            {canReview && (
              <section ref={editSectionRef} className="km-drawer-section">
                <h3>Review URL</h3>
                <label className="km-field">
                  <span className="label">Replace URL and verify</span>
                  <input
                    className="km-input"
                    value={replaceUrl}
                    onChange={(event) => setReplaceUrl(event.target.value)}
                    placeholder="https://..."
                  />
                </label>
                <label className="km-field">
                  <span className="label">Reason</span>
                  <input
                    className="km-input"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    placeholder="Optional review note"
                  />
                </label>

                <div className="km-drawer-actions">
                  <button
                    className="km-button primary"
                    type="button"
                    disabled={submitting}
                    onClick={() => runAction("verify")}
                  >
                    Mark Verified
                  </button>
                  <button
                    className="km-button"
                    type="button"
                    disabled={submitting}
                    onClick={() => runAction("replace_and_verify")}
                  >
                    Replace URL and Verify
                  </button>
                  <button
                    className="km-button"
                    type="button"
                    disabled={submitting}
                    onClick={() => runAction("needs_review")}
                  >
                    Mark Needs Review
                  </button>
                  <button
                    className="km-button"
                    type="button"
                    disabled={submitting}
                    onClick={() => runAction("invalid")}
                  >
                    Mark Invalid
                  </button>
                </div>
              </section>
            )}

            {detail.urlHistory?.length > 0 && (
              <div className="km-field">
                <label>URL history</label>
                <ul>
                  {detail.urlHistory.map((entry) => (
                    <li key={`${entry.changedAt}-${entry.newOriginalSourceUrl}`}>
                      {entry.previousOriginalSourceUrl || "—"} → {entry.newOriginalSourceUrl}
                      {" "}
                      <span className="km-muted">
                        ({entry.changedBy}, {entry.changedAt})
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </aside>
    </div>
  );
}

function Field({ label, value, isUrl = false }) {
  return (
    <div className="km-field">
      <label>{label}</label>
      <div className="value">
        {isUrl && value && value !== "—" ? (
          <a className="km-url" href={value} target="_blank" rel="noreferrer">
            {value}
          </a>
        ) : (
          value
        )}
      </div>
    </div>
  );
}
