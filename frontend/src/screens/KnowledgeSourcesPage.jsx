import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import AddSourceDrawer from "../components/knowledge/AddSourceDrawer";
import SourceVerificationDrawer from "../components/knowledge/SourceVerificationDrawer";
import KnowledgeSourcePdfPreview from "../components/knowledge/KnowledgeSourcePdfPreview";
import { useAuth } from "../lib/authContext";
import { fetchKnowledgeSources, resolveSourceOpenUrl } from "../lib/knowledgeManagementApi";

const STATUS_LABELS = {
  verified: "Verified",
  needs_review: "Needs Review",
  invalid: "Invalid",
  missing: "Missing URL",
};

const STATUS_PRIORITY = {
  invalid: 0,
  missing: 1,
  needs_review: 2,
  verified: 3,
};

const VERIFIED_DATE_FORMATTER = new Intl.DateTimeFormat("en", {
  month: "short",
  day: "numeric",
  year: "numeric",
});

function StatusBadge({ status }) {
  return <span className={`km-badge ${status}`}>{STATUS_LABELS[status] || status}</span>;
}

function sourceSearchText(row) {
  return [
    row.source,
    row.sourceId,
    row.organization,
    row.version,
    row.originalSourceUrl,
    row.navigationUrl,
    row.doi,
    row.urlMethodLabel,
    row.verificationStatus,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

function sourceLinkLabel(value) {
  if (!value) return null;
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return value;
  }
}

function formatVerifiedDate(value) {
  if (!value) return "Not verified";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return VERIFIED_DATE_FORMATTER.format(parsed);
}

export default function KnowledgeSourcesPage() {
  const { hasPermission, signOut } = useAuth();
  const canReview = hasPermission("km:review");
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState(null);
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState("attention");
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
    const normalizedQuery = query.trim().toLowerCase();
    const filtered = (payload?.sources || []).filter((row) => {
      if (statusFilter && row.verificationStatus !== statusFilter) return false;
      return !normalizedQuery || sourceSearchText(row).includes(normalizedQuery);
    });

    return [...filtered].sort((left, right) => {
      if (sortBy === "name") {
        return String(left.source || left.sourceId).localeCompare(String(right.source || right.sourceId));
      }
      if (sortBy === "recent") {
        const dateOrder = String(right.lastVerified || "").localeCompare(String(left.lastVerified || ""));
        if (dateOrder) return dateOrder;
      }
      const priorityOrder = (STATUS_PRIORITY[left.verificationStatus] ?? 9)
        - (STATUS_PRIORITY[right.verificationStatus] ?? 9);
      if (priorityOrder) return priorityOrder;
      return String(left.source || left.sourceId).localeCompare(String(right.source || right.sourceId));
    });
  }, [payload, query, sortBy, statusFilter]);

  const summary = payload?.summary || {
    total: 0,
    verified: 0,
    needs_review: 0,
    invalid: 0,
    missing: 0,
  };
  const hasActiveFilters = Boolean(statusFilter || query.trim());

  return (
    <div className="km-shell km-sources-shell">
      <main className="km-page-frame">
        <div className="km-header">
          <div className="km-header-copy">
            <p className="km-eyebrow">OpenRx Knowledge Management</p>
            <h1>Knowledge Sources</h1>
            <p className="km-header-description">
              Review clinical source provenance, verify publication links, and keep every
              knowledge artifact traceable to its origin.
            </p>
          </div>
          <div className="km-header-actions">
            {canReview && (
              <button className="km-button primary km-add-source-button" type="button" onClick={() => setShowAddSource(true)}>
                <span aria-hidden="true">＋</span>
                Add source
              </button>
            )}
            <button className="km-button subtle" type="button" onClick={signOut}>
              Sign out
            </button>
          </div>
        </div>

        <nav className="km-nav" aria-label="Knowledge management">
          <Link to="/knowledge-management">Overview</Link>
          <Link className="active" to="/knowledge-management/sources" aria-current="page">
            Knowledge Sources
          </Link>
          <Link to="/knowledge-management/substance-intake">Substance Intake</Link>
        </nav>

        <section className="km-summary-grid" aria-label="Source status filters">
          <SummaryCard
            label="All Sources"
            helper="Source registry"
            value={summary.total}
            tone="all"
            active={!statusFilter}
            onClick={() => setStatusFilter(null)}
          />
          <SummaryCard
            label="Verified"
            helper="Ready for use"
            value={summary.verified}
            tone="verified"
            active={statusFilter === "verified"}
            onClick={() => setStatusFilter("verified")}
          />
          <SummaryCard
            label="Needs Review"
            helper="Review queue"
            value={summary.needs_review}
            tone="needs-review"
            active={statusFilter === "needs_review"}
            onClick={() => setStatusFilter("needs_review")}
          />
          <SummaryCard
            label="Invalid"
            helper="Action required"
            value={summary.invalid}
            tone="invalid"
            active={statusFilter === "invalid"}
            onClick={() => setStatusFilter("invalid")}
          />
          <SummaryCard
            label="Missing URL"
            helper="Needs provenance"
            value={summary.missing}
            tone="missing"
            active={statusFilter === "missing"}
            onClick={() => setStatusFilter("missing")}
          />
        </section>

        <section className="km-registry" aria-labelledby="km-registry-title">
          <div className="km-registry-header">
            <div>
              <p className="km-section-kicker">Source registry</p>
              <h2 id="km-registry-title">Clinical evidence library</h2>
            </div>
            <p className="km-result-count" aria-live="polite">
              Showing <strong>{rows.length}</strong> of {summary.total} sources
            </p>
          </div>

          <div className="km-toolbar">
            <label className="km-search-field">
              <span className="sr-only">Search knowledge sources</span>
              <span className="km-search-icon" aria-hidden="true">⌕</span>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search by title, organization, source ID, DOI, or URL"
              />
            </label>
            <label className="km-sort-field">
              <span>Sort by</span>
              <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                <option value="attention">Needs attention</option>
                <option value="name">Source name</option>
                <option value="recent">Recently verified</option>
              </select>
            </label>
            {hasActiveFilters && (
              <button
                className="km-button clear"
                type="button"
                onClick={() => {
                  setQuery("");
                  setStatusFilter(null);
                }}
              >
                Clear filters
              </button>
            )}
          </div>

          {loading && <LoadingState />}
          {error && (
            <div className="km-feedback error" role="alert">
              <div>
                <strong>Knowledge sources could not be loaded.</strong>
                <p>{error}</p>
              </div>
              <button className="km-button" type="button" onClick={() => refresh()}>
                Try again
              </button>
            </div>
          )}

          {!loading && !error && (
            <div className="km-table-wrap">
              <table className="km-table">
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Publication link</th>
                    <th>Status</th>
                    <th>Last checked</th>
                    <th>Linked records</th>
                    <th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => {
                    const openUrl = resolveSourceOpenUrl(row);
                    const hasPdf = Boolean(row.localPdf);
                    return (
                      <tr key={row.sourceId}>
                        <td data-label="Source">
                          <div className="km-source-cell">
                            <strong>{row.source}</strong>
                            <div className="km-source-meta">
                              {row.organization && <span>{row.organization}</span>}
                              {row.version && <span>{row.version}</span>}
                            </div>
                            <code>{row.sourceId}</code>
                          </div>
                        </td>
                        <td data-label="Publication link">
                          {openUrl ? (
                            <div className="km-publication-cell">
                              <a href={openUrl} target="_blank" rel="noreferrer">
                                {sourceLinkLabel(openUrl)} <span aria-hidden="true">↗</span>
                              </a>
                              <span>{row.urlMethodLabel || "Publication source"}</span>
                            </div>
                          ) : (
                            <span className="km-missing-link">No source URL</span>
                          )}
                        </td>
                        <td data-label="Status">
                          <StatusBadge status={row.verificationStatus} />
                        </td>
                        <td data-label="Last checked">
                          <span className="km-date-value">{formatVerifiedDate(row.lastVerified)}</span>
                        </td>
                        <td data-label="Linked records">
                          <div className="km-record-chips">
                            {hasPdf && <span>PDF</span>}
                            <span>{row.evidenceCount || 0} evidence</span>
                            {(row.snapshotIds || []).length > 0 && (
                              <span>{row.snapshotIds.length} snapshot{row.snapshotIds.length === 1 ? "" : "s"}</span>
                            )}
                          </div>
                        </td>
                        <td data-label="Actions">
                          <RowActions
                            row={row}
                            canReview={canReview}
                            openUrl={openUrl}
                            hasPdf={hasPdf}
                            onOpenDrawer={openDrawer}
                            onOpenPdf={openPdfPreview}
                          />
                        </td>
                      </tr>
                    );
                  })}
                  {rows.length === 0 && (
                    <tr>
                      <td colSpan="6">
                        <div className="km-empty-state">
                          <span aria-hidden="true">⌕</span>
                          <strong>No sources match these filters</strong>
                          <p>Try a broader search or clear the current status filter.</p>
                          <button
                            className="km-button"
                            type="button"
                            onClick={() => {
                              setQuery("");
                              setStatusFilter(null);
                            }}
                          >
                            Clear filters
                          </button>
                        </div>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>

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

function RowActions({ row, canReview, openUrl, hasPdf, onOpenDrawer, onOpenPdf }) {
  function selectAction(event, action) {
    event.currentTarget.closest("details")?.removeAttribute("open");
    action();
  }

  return (
    <div className="km-row-actions">
      <button
        className="km-button primary compact"
        type="button"
        onClick={() => onOpenDrawer(row.sourceId, canReview ? "verify" : "evidence")}
      >
        {canReview ? "Review" : "View details"}
      </button>
      <details className="km-action-menu">
        <summary aria-label={`More actions for ${row.source}`}>More</summary>
        <div className="km-action-menu-panel">
          {openUrl && (
            <a href={openUrl} target="_blank" rel="noreferrer">
              Open publication <span aria-hidden="true">↗</span>
            </a>
          )}
          {hasPdf && (
            <button type="button" onClick={(event) => selectAction(event, () => onOpenPdf({ sourceId: row.sourceId, title: row.source }))}>
              Preview PDF
            </button>
          )}
          <button type="button" onClick={(event) => selectAction(event, () => onOpenDrawer(row.sourceId, "evidence"))}>
            View evidence
          </button>
          {(row.snapshotIds || []).length > 0 && (
            <button type="button" onClick={(event) => selectAction(event, () => onOpenDrawer(row.sourceId, "snapshots"))}>
              View snapshots
            </button>
          )}
          {canReview && (
            <button type="button" onClick={(event) => selectAction(event, () => onOpenDrawer(row.sourceId, "edit"))}>
              Edit source URL
            </button>
          )}
          {canReview && hasPdf && (
            <button type="button" onClick={(event) => selectAction(event, () => onOpenDrawer(row.sourceId, "replace_pdf"))}>
              Replace PDF
            </button>
          )}
        </div>
      </details>
    </div>
  );
}

function SummaryCard({ label, helper, value, tone, active, onClick }) {
  return (
    <button
      type="button"
      className={`km-summary-card ${tone}${active ? " active" : ""}`}
      aria-pressed={active}
      onClick={onClick}
    >
      <span className="km-summary-dot" aria-hidden="true" />
      <span className="km-summary-copy">
        <span className="label">{label}</span>
        <span className="helper">{helper}</span>
      </span>
      <span className="value">{value}</span>
    </button>
  );
}

function LoadingState() {
  return (
    <div className="km-loading-state" role="status" aria-label="Loading knowledge sources">
      {[0, 1, 2, 3].map((item) => (
        <div className="km-loading-row" key={item}>
          <span />
          <span />
          <span />
        </div>
      ))}
    </div>
  );
}
