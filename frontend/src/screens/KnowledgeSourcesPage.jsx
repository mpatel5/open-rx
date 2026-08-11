import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import AddSourceDrawer from "../components/knowledge/AddSourceDrawer";
import SourceVerificationDrawer from "../components/knowledge/SourceVerificationDrawer";
import KnowledgeSourcePdfPreview from "../components/knowledge/KnowledgeSourcePdfPreview";
import { useAuth } from "../lib/authContext";
import { fetchKnowledgeSources, resolveSourceOpenUrl } from "../lib/knowledgeManagementApi";

function StatusBadge({ status }) {
  const label = {
    verified: "Verified",
    needs_review: "Needs Review",
    invalid: "Invalid",
    missing: "Missing",
  }[status] || status;
  return <span className={`km-badge ${status}`}>{label}</span>;
}

export default function KnowledgeSourcesPage() {
  const { hasPermission, signOut } = useAuth();
  const canReview = hasPermission("km:review");
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState(null);
  const [selectedSourceId, setSelectedSourceId] = useState(null);
  const [drawerMode, setDrawerMode] = useState("verify");
  const [pdfPreview, setPdfPreview] = useState(null);
  const [showAddSource, setShowAddSource] = useState(false);

  function openDrawer(sourceId, mode = "verify") {
    setDrawerMode(mode);
    setSelectedSourceId(sourceId);
  }

  function closeDrawer() {
    setSelectedSourceId(null);
    setDrawerMode("verify");
  }

  function openPdfPreview({ sourceId, title }) {
    setPdfPreview({
      sourceId,
      title: title || sourceId,
    });
  }

  const refresh = useCallback(({ silent = false } = {}) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    return fetchKnowledgeSources()
      .then(setPayload)
      .catch((err) => {
        if (!silent) setError(err.message);
      })
      .finally(() => {
        if (!silent) setLoading(false);
      });
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const rows = useMemo(() => {
    const sources = payload?.sources || [];
    if (!statusFilter) return sources;
    return sources.filter((row) => row.verificationStatus === statusFilter);
  }, [payload, statusFilter]);

  const summary = payload?.summary || {
    total: 0,
    verified: 0,
    needs_review: 0,
    invalid: 0,
    missing: 0,
  };

  return (
    <div className="km-shell">
      <div className="km-header">
        <div>
          <p className="km-muted">OpenRx Knowledge Management</p>
          <h1>Knowledge Sources</h1>
          <p className="km-muted">
            Govern originalSourceUrl provenance. Clinicians can view verified sources but cannot
            change verification status here.
          </p>
        </div>
        <div className="km-header-actions">
          {canReview && (
            <button className="km-button primary" type="button" onClick={() => setShowAddSource(true)}>
              Add source
            </button>
          )}
          <button className="km-button" type="button" onClick={signOut}>
            Sign out
          </button>
        </div>
      </div>

      <nav className="km-nav">
        <Link to="/knowledge-management">Overview</Link>
        <Link to="/knowledge-management/sources">Knowledge Sources</Link>
        <Link to="/knowledge-management/substance-intake">Substance Intake</Link>
      </nav>

      <div className="km-summary-grid">
        <SummaryCard
          label="Total Sources"
          value={summary.total}
          active={!statusFilter}
          onClick={() => setStatusFilter(null)}
        />
        <SummaryCard
          label="Verified"
          value={summary.verified}
          active={statusFilter === "verified"}
          onClick={() => setStatusFilter("verified")}
        />
        <SummaryCard
          label="Needs Review"
          value={summary.needs_review}
          active={statusFilter === "needs_review"}
          onClick={() => setStatusFilter("needs_review")}
        />
        <SummaryCard
          label="Invalid"
          value={summary.invalid}
          active={statusFilter === "invalid"}
          onClick={() => setStatusFilter("invalid")}
        />
        <SummaryCard
          label="Missing URL"
          value={summary.missing}
          active={statusFilter === "missing"}
          onClick={() => setStatusFilter("missing")}
        />
      </div>

      {loading && <p className="km-muted">Loading knowledge sources…</p>}
      {error && <p className="km-muted">{error}</p>}

      {!loading && !error && (
        <div className="km-table-wrap">
          <table className="km-table">
            <thead>
              <tr>
                <th>Source</th>
                <th>Organization</th>
                <th>Version</th>
                <th>Original Source URL</th>
                <th>URL Method</th>
                <th>Verification Status</th>
                <th>Last Verified</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const openUrl = resolveSourceOpenUrl(row);
                const hasPdf = Boolean(row.localPdf);
                return (
                <tr key={row.sourceId}>
                  <td>
                    <strong>{row.source}</strong>
                    <div className="km-muted">{row.sourceId}</div>
                  </td>
                  <td>{row.organization || "—"}</td>
                  <td>{row.version || "—"}</td>
                  <td className="km-url">
                    {row.originalSourceUrl ? (
                      <a href={row.originalSourceUrl} target="_blank" rel="noreferrer">
                        {row.originalSourceUrl}
                      </a>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>{row.urlMethodLabel}</td>
                  <td>
                    <StatusBadge status={row.verificationStatus} />
                  </td>
                  <td>{row.lastVerified || "—"}</td>
                  <td>
                    <div className="km-actions">
                      {openUrl && (
                        <a
                          className="km-button"
                          href={openUrl}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Open source
                        </a>
                      )}
                      {canReview && (
                        <button
                          className="km-button primary"
                          type="button"
                          onClick={() => openDrawer(row.sourceId, "verify")}
                        >
                          Verify
                        </button>
                      )}
                      {canReview && (
                        <button
                          className="km-button"
                          type="button"
                          onClick={() => openDrawer(row.sourceId, "edit")}
                        >
                          Edit
                        </button>
                      )}
                      {canReview && hasPdf && (
                        <button
                          className="km-button"
                          type="button"
                          onClick={() => openDrawer(row.sourceId, "replace_pdf")}
                        >
                          Replace PDF
                        </button>
                      )}
                      <button
                        className="km-button"
                        type="button"
                        onClick={() => openDrawer(row.sourceId, "evidence")}
                      >
                        View evidence
                      </button>
                      {hasPdf && (
                        <button
                          className="km-button"
                          type="button"
                          title={row.localPdf}
                          onClick={() =>
                            openPdfPreview({ sourceId: row.sourceId, title: row.source })
                          }
                        >
                          View PDF
                        </button>
                      )}
                      {(row.snapshotIds || []).length > 0 && (
                        <button
                          className="km-button"
                          type="button"
                          onClick={() => openDrawer(row.sourceId, "snapshots")}
                        >
                          View snapshots
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
              })}
            </tbody>
          </table>
        </div>
      )}

      {showAddSource && (
        <AddSourceDrawer
          onClose={() => setShowAddSource(false)}
          onCreated={(detail) => {
            setShowAddSource(false);
            refresh({ silent: true });
            openDrawer(detail.sourceId, "verify");
          }}
        />
      )}

      {pdfPreview && (
        <KnowledgeSourcePdfPreview
          sourceId={pdfPreview.sourceId}
          title={pdfPreview.title}
          onClose={() => setPdfPreview(null)}
        />
      )}

      {selectedSourceId && (
        <SourceVerificationDrawer
          sourceId={selectedSourceId}
          mode={drawerMode}
          canReview={canReview}
          onClose={closeDrawer}
          onUpdated={() => refresh({ silent: true })}
          onPreviewPdf={(detail) =>
            openPdfPreview({
              sourceId: detail.sourceId,
              title: detail.documentTitle || detail.sourceId,
            })
          }
        />
      )}
    </div>
  );
}

function SummaryCard({ label, value, active, onClick }) {
  return (
    <button
      type="button"
      className={`km-summary-card${active ? " active" : ""}`}
      onClick={onClick}
    >
      <div className="label">{label}</div>
      <div className="value">{value}</div>
    </button>
  );
}
