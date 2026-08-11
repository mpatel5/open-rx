import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../lib/authContext";
import {
  SUBSTANCE_INTAKE_PUBLISHERS,
  SUBSTANCE_INTAKE_SOURCE_TYPES,
  fetchSubstanceIntakeRecords,
  importSubstanceSourceManual,
} from "../lib/knowledgeManagementApi";
import "../styles/knowledge-management.css";

function ReviewBadge({ status }) {
  const label = {
    needs_review: "Needs Review",
    verified: "Verified",
    in_review: "In Review",
    approved: "Approved",
    rejected: "Rejected",
  }[status] || status;
  return <span className={`km-badge ${status === "needs_review" ? "needs_review" : status}`}>{label}</span>;
}

function AdmissionBadge({ status, label }) {
  return <span className={`km-badge ${status === "admitted_to_staging" ? "verified" : "needs_review"}`}>{label}</span>;
}

export default function SubstanceManualIntakePage() {
  const { hasPermission, signOut } = useAuth();
  const canReview = hasPermission("km:review");
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState("all");
  const [showImport, setShowImport] = useState(false);
  const [importState, setImportState] = useState({
    file: null,
    sourceUrl: "",
    publisher: "CDC",
    sourceType: "cdc_guideline",
    title: "",
    publicationDate: "",
    dryRun: true,
  });
  const [importBusy, setImportBusy] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [importError, setImportError] = useState(null);

  const refresh = useCallback(({ silent = false } = {}) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    return fetchSubstanceIntakeRecords()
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
    const records = payload?.records || [];
    if (filter === "manual") return records.filter((row) => row.importMethod === "manual");
    if (filter === "pending") {
      return records.filter((row) => row.evidenceAdmissionStatus === "manual_intake_pending");
    }
    if (filter === "needs_review") return records.filter((row) => row.reviewStatus === "needs_review");
    return records;
  }, [payload, filter]);

  const summary = payload?.summary || {
    total: 0,
    manual: 0,
    automated: 0,
    needs_review: 0,
    pending_extraction: 0,
    admitted_to_staging: 0,
  };

  const sourceTypeOptions = SUBSTANCE_INTAKE_SOURCE_TYPES.filter(
    (option) => option.publisher === importState.publisher,
  );

  async function handleImportSubmit(event) {
    event.preventDefault();
    if (!importState.file) {
      setImportError("Select an official PDF or HTML file.");
      return;
    }
    setImportBusy(true);
    setImportError(null);
    setImportResult(null);
    try {
      const result = await importSubstanceSourceManual({
        file: importState.file,
        sourceUrl: importState.sourceUrl,
        publisher: importState.publisher,
        sourceType: importState.sourceType,
        title: importState.title,
        publicationDate: importState.publicationDate,
        dryRun: importState.dryRun,
      });
      setImportResult(result);
      if (!importState.dryRun) {
        setShowImport(false);
        refresh({ silent: true });
      }
    } catch (err) {
      setImportError(err.message);
    } finally {
      setImportBusy(false);
    }
  }

  return (
    <div className="km-shell">
      <div className="km-header">
        <div>
          <p className="km-muted">OpenRx Knowledge Management</p>
          <h1>Substance Manual Intake</h1>
          <p className="km-muted">
            Review governed CDC and SAMHSA artifacts registered through manual intake or automated sync.
            Nothing is activated automatically.
          </p>
        </div>
        <div className="km-header-actions">
          {canReview && (
            <button className="km-button primary" type="button" onClick={() => setShowImport(true)}>
              Import official file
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
        <Link className="active" to="/knowledge-management/substance-intake">
          Substance Intake
        </Link>
      </nav>

      <div className="km-summary-grid">
        <SummaryCard label="Total" value={summary.total} active={filter === "all"} onClick={() => setFilter("all")} />
        <SummaryCard
          label="Manual intake"
          value={summary.manual}
          active={filter === "manual"}
          onClick={() => setFilter("manual")}
        />
        <SummaryCard
          label="Pending extraction"
          value={summary.pending_extraction}
          active={filter === "pending"}
          onClick={() => setFilter("pending")}
        />
        <SummaryCard
          label="Needs review"
          value={summary.needs_review}
          active={filter === "needs_review"}
          onClick={() => setFilter("needs_review")}
        />
        <SummaryCard label="In staging" value={summary.admitted_to_staging} active={false} onClick={() => {}} />
      </div>

      {loading && <p className="km-muted">Loading substance intake registry…</p>}
      {error && <p className="km-muted">{error}</p>}

      {!loading && !error && (
        <div className="km-table-wrap">
          <table className="km-table">
            <thead>
              <tr>
                <th>Source</th>
                <th>Publisher</th>
                <th>Version / date</th>
                <th>Official URL</th>
                <th>Hash</th>
                <th>License</th>
                <th>Third-party</th>
                <th>Evidence admission</th>
                <th>Review</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.sourceId}>
                  <td>
                    <strong>{row.title}</strong>
                    <div className="km-muted">{row.sourceId}</div>
                    <div className="km-muted">{row.importMethod === "manual" ? "Manual intake" : "Automated sync"}</div>
                  </td>
                  <td>{row.publisher}</td>
                  <td>
                    {row.documentVersion || "—"}
                    {row.publicationDate ? <div className="km-muted">{row.publicationDate}</div> : null}
                  </td>
                  <td className="km-url">
                    {row.officialSourceUrl ? (
                      <a href={row.officialSourceUrl} target="_blank" rel="noreferrer">
                        {row.officialSourceUrl}
                      </a>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    <code>{row.contentHash ? `${row.contentHash.slice(0, 12)}…` : "—"}</code>
                  </td>
                  <td>{row.licenseStatus || "—"}</td>
                  <td>{row.thirdPartyContentStatus || "—"}</td>
                  <td>
                    <AdmissionBadge status={row.evidenceAdmissionStatus} label={row.evidenceAdmissionLabel} />
                    {(row.snapshotIds || []).length > 0 && (
                      <div className="km-muted">{row.snapshotIds.join(", ")}</div>
                    )}
                  </td>
                  <td>
                    <ReviewBadge status={row.reviewStatus} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {showImport && (
        <div className="km-drawer-backdrop" role="presentation" onClick={() => setShowImport(false)}>
          <div
            className="km-drawer"
            role="dialog"
            aria-labelledby="substance-import-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="km-drawer-header">
              <h2 id="substance-import-title">Import official substance source</h2>
              <button className="km-button" type="button" onClick={() => setShowImport(false)}>
                Close
              </button>
            </div>
            <p className="km-muted">
              Download the official PDF or HTML from the publisher site, then register it here. Automated
              retrieval is not attempted for blocked publishers.
            </p>
            <form className="km-form" onSubmit={handleImportSubmit}>
              <label>
                Official file (PDF or HTML)
                <input
                  type="file"
                  accept=".pdf,.html,.htm,application/pdf,text/html"
                  onChange={(event) =>
                    setImportState((prev) => ({ ...prev, file: event.target.files?.[0] || null }))
                  }
                />
              </label>
              <label>
                Official source URL
                <input
                  type="url"
                  required
                  value={importState.sourceUrl}
                  onChange={(event) => setImportState((prev) => ({ ...prev, sourceUrl: event.target.value }))}
                  placeholder="https://www.cdc.gov/..."
                />
              </label>
              <label>
                Publisher
                <select
                  value={importState.publisher}
                  onChange={(event) =>
                    setImportState((prev) => ({
                      ...prev,
                      publisher: event.target.value,
                      sourceType:
                        SUBSTANCE_INTAKE_SOURCE_TYPES.find((item) => item.publisher === event.target.value)?.id ||
                        prev.sourceType,
                    }))
                  }
                >
                  {SUBSTANCE_INTAKE_PUBLISHERS.map((publisher) => (
                    <option key={publisher} value={publisher}>
                      {publisher}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Source type
                <select
                  value={importState.sourceType}
                  onChange={(event) => setImportState((prev) => ({ ...prev, sourceType: event.target.value }))}
                >
                  {sourceTypeOptions.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Title (optional)
                <input
                  type="text"
                  value={importState.title}
                  onChange={(event) => setImportState((prev) => ({ ...prev, title: event.target.value }))}
                />
              </label>
              <label>
                Publication date (optional)
                <input
                  type="date"
                  value={importState.publicationDate}
                  onChange={(event) => setImportState((prev) => ({ ...prev, publicationDate: event.target.value }))}
                />
              </label>
              <label className="km-checkbox">
                <input
                  type="checkbox"
                  checked={importState.dryRun}
                  onChange={(event) => setImportState((prev) => ({ ...prev, dryRun: event.target.checked }))}
                />
                Dry run (validate only)
              </label>
              {importError && <p className="km-muted">{importError}</p>}
              {importResult && (
                <pre className="km-code-block">{JSON.stringify(importResult, null, 2)}</pre>
              )}
              <div className="km-drawer-actions">
                <button className="km-button primary" type="submit" disabled={importBusy}>
                  {importBusy ? "Importing…" : importState.dryRun ? "Validate import" : "Register import"}
                </button>
              </div>
            </form>
          </div>
        </div>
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
