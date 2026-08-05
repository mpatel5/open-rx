import { useEffect, useMemo, useState } from "react";
import {
  CLINICAL_DOMAINS,
  createKnowledgeSource,
  slugifySourceId,
} from "../../lib/knowledgeManagementApi";

export default function AddSourceDrawer({ onClose, onCreated }) {
  const [sourceId, setSourceId] = useState("");
  const [title, setTitle] = useState("");
  const [organization, setOrganization] = useState("");
  const [organizationSlug, setOrganizationSlug] = useState("");
  const [clinicalDomain, setClinicalDomain] = useState("infectious");
  const [version, setVersion] = useState("");
  const [originalSourceUrl, setOriginalSourceUrl] = useState("");
  const [navigationUrl, setNavigationUrl] = useState("");
  const [file, setFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const suggestedSourceId = useMemo(() => slugifySourceId(title), [title]);

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  async function handleSubmit(event) {
    event.preventDefault();
    if (!file) {
      setError("Choose a PDF to upload.");
      return;
    }

    const resolvedSourceId = sourceId || suggestedSourceId;
    if (!resolvedSourceId) {
      setError("Source ID is required.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const payload = await createKnowledgeSource({
        file,
        sourceId: resolvedSourceId,
        title,
        organization,
        clinicalDomain,
        organizationSlug,
        version,
        originalSourceUrl,
        navigationUrl,
      });
      onCreated?.(payload);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="km-drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        className="km-drawer km-drawer-wide"
        role="dialog"
        aria-modal="true"
        aria-label="Add knowledge source"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="km-drawer-toolbar">
          <span className="km-drawer-toolbar-label">New source</span>
          <button className="km-icon-button" type="button" onClick={onClose} aria-label="Close add source form">
            ×
          </button>
        </div>

        <div className="km-drawer-heading">
          <p className="km-eyebrow">Knowledge intake</p>
          <h2>Add Knowledge Source</h2>
          <p>
            Upload an authorized guideline PDF. New sources enter the review queue until their
            publication URL is verified.
          </p>
        </div>

        <form className="km-form km-add-source-form" onSubmit={handleSubmit}>
          <label className="km-field">
            <span className="label">PDF file</span>
            <input
              className="km-input"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(event) => setFile(event.target.files?.[0] || null)}
              required
            />
          </label>

          <label className="km-field">
            <span className="label">Document title</span>
            <input
              className="km-input"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="IDSA Community-Acquired Pneumonia Guideline"
              required
            />
          </label>

          <label className="km-field">
            <span className="label">Source ID</span>
            <input
              className="km-input"
              value={sourceId}
              onChange={(event) => setSourceId(slugifySourceId(event.target.value))}
              placeholder={suggestedSourceId || "my_guideline_2026"}
            />
            <span className="km-muted">Lowercase letters, numbers, and underscores only.</span>
          </label>

          <label className="km-field">
            <span className="label">Organization</span>
            <input
              className="km-input"
              value={organization}
              onChange={(event) => setOrganization(event.target.value)}
              placeholder="IDSA"
              required
            />
          </label>

          <label className="km-field">
            <span className="label">Organization folder slug</span>
            <input
              className="km-input"
              value={organizationSlug}
              onChange={(event) => setOrganizationSlug(slugifySourceId(event.target.value))}
              placeholder={slugifySourceId(organization) || "idsa"}
            />
          </label>

          <label className="km-field">
            <span className="label">Clinical domain</span>
            <select
              className="km-input"
              value={clinicalDomain}
              onChange={(event) => setClinicalDomain(event.target.value)}
            >
              {CLINICAL_DOMAINS.map((domain) => (
                <option key={domain} value={domain}>
                  {domain}
                </option>
              ))}
            </select>
          </label>

          <label className="km-field">
            <span className="label">Version / year</span>
            <input
              className="km-input"
              value={version}
              onChange={(event) => setVersion(event.target.value)}
              placeholder="2026"
            />
          </label>

          <label className="km-field">
            <span className="label">Original source URL</span>
            <input
              className="km-input"
              value={originalSourceUrl}
              onChange={(event) => setOriginalSourceUrl(event.target.value)}
              placeholder="https://..."
            />
          </label>

          <label className="km-field">
            <span className="label">Navigation URL</span>
            <input
              className="km-input"
              value={navigationUrl}
              onChange={(event) => setNavigationUrl(event.target.value)}
              placeholder="https://..."
            />
          </label>

          {error && <div className="km-feedback error compact" role="alert">{error}</div>}

          <div className="km-drawer-actions">
            <button className="km-button primary" type="submit" disabled={submitting}>
              {submitting ? "Uploading…" : "Create source"}
            </button>
          </div>
        </form>
      </aside>
    </div>
  );
}
