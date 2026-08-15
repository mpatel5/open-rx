import { useEffect, useRef } from "react";

function isHttpUrl(value) {
  return typeof value === "string" && /^https?:\/\//i.test(value);
}

function ExternalLink({ href, children }) {
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

import { resolveKnowledgeSource } from "../../lib/knowledgeSourceRegistry.js";

function GuidelineDetail({ guideline, onViewSource, onViewCriterion, onViewProvenance }) {
  const source = resolveKnowledgeSource(guideline);
  const originalSourceUrl = isHttpUrl(source.originalSourceUrl) ? source.originalSourceUrl : null;
  const navigationUrl = isHttpUrl(source.navigationUrl) ? source.navigationUrl : null;
  const visitUrl = originalSourceUrl || navigationUrl;

  return (
    <article className="cmc-guideline-detail">
      <h3 className="cmc-guideline-detail-title">
        {guideline.guidelineDisplay || guideline.guideline || guideline.title}
      </h3>
      <dl className="cmc-guideline-detail-grid">
        {guideline.medication ? (
          <>
            <dt>Medication</dt>
            <dd>{guideline.medication}</dd>
          </>
        ) : null}
        {guideline.population ? (
          <>
            <dt>Population</dt>
            <dd>{guideline.population}</dd>
          </>
        ) : null}
        {guideline.guidelineConcern ? (
          <>
            <dt>Guideline concern</dt>
            <dd>{guideline.guidelineConcern}</dd>
          </>
        ) : null}
        {guideline.howItSupports ? (
          <>
            <dt>How it supports this finding</dt>
            <dd>{guideline.howItSupports}</dd>
          </>
        ) : null}
        {guideline.recommendationRelationship ? (
          <>
            <dt>Recommendation relationship</dt>
            <dd>
              <p>{guideline.recommendationRelationship}</p>
              {guideline.recommendationNote ? (
                <p className="muted cmc-guideline-relationship-note">{guideline.recommendationNote}</p>
              ) : null}
            </dd>
          </>
        ) : null}
      </dl>

      <div className="cmc-guideline-source-details">
        <h4>Exact document metadata</h4>
        <dl className="cmc-guideline-detail-grid">
          <dt>Organization</dt>
          <dd>{source.organization || "—"}</dd>
          <dt>Guideline title</dt>
          <dd>{source.title || source.guideline || guideline.document || guideline.guideline || "—"}</dd>
          <dt>Version</dt>
          <dd>{source.version || "—"}</dd>
          <dt>Publisher</dt>
          <dd>{source.publisher || "—"}</dd>
          <dt>Publication date</dt>
          <dd>{source.publicationDate || "—"}</dd>
          <dt>DOI</dt>
          <dd>{source.doi || "—"}</dd>
          <dt>Section/table</dt>
          <dd>{guideline.sectionLocator || "—"}</dd>
          <dt>Source ID</dt>
          <dd>{source.sourceId || "—"}</dd>
          <dt>Snapshot ID</dt>
          <dd>{source.snapshotId || guideline.snapshotId || guideline.knowledgeSnapshotId || "—"}</dd>
          <dt>Original source URL</dt>
          <dd>
            {originalSourceUrl ? (
              <ExternalLink href={originalSourceUrl}>{originalSourceUrl}</ExternalLink>
            ) : (
              "—"
            )}
          </dd>
          <dt>Local PDF</dt>
          <dd>{source.localPdf || "—"}</dd>
          <dt>Content hash</dt>
          <dd>{source.contentHash || guideline.contentHash || "—"}</dd>
          <dt>Retrieved at</dt>
          <dd>{source.retrievedAt || "—"}</dd>
        </dl>
      </div>

      <div className="cmc-guideline-detail-actions">
        {visitUrl ? (
          <a className="secondary-button" href={visitUrl} target="_blank" rel="noreferrer">
            Visit guideline
          </a>
        ) : (
          <button type="button" className="secondary-button" onClick={() => onViewSource(guideline)}>
            View source
          </button>
        )}
        <button type="button" className="secondary-button" onClick={() => onViewCriterion(guideline)}>
          View extracted criterion
        </button>
        <button type="button" className="secondary-button" onClick={() => onViewProvenance(guideline)}>
          View knowledge provenance
        </button>
      </div>
    </article>
  );
}

export default function SupportingGuidelinesDrawer({
  findingTitle,
  guidelines,
  onClose,
  onViewSource,
  onViewCriterion,
  onViewProvenance,
}) {
  const panelRef = useRef(null);

  useEffect(() => {
    panelRef.current?.focus();
  }, []);

  if (!guidelines?.length) return null;

  return (
    <div className="cmc-guidelines-drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        ref={panelRef}
        className="cmc-guidelines-drawer"
        role="dialog"
        aria-labelledby="cmc-guidelines-drawer-title"
        aria-modal="true"
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="cmc-guidelines-drawer-header">
          <div>
            <p className="cmc-guidelines-drawer-kicker">Supporting guidelines</p>
            <h2 id="cmc-guidelines-drawer-title" className="cmc-guidelines-drawer-title">
              {findingTitle || "Clinical finding"}
            </h2>
          </div>
          <button type="button" className="secondary-button" onClick={onClose}>
            Close
          </button>
        </header>

        <div className="cmc-guidelines-drawer-body">
          {guidelines.map((guideline) => (
            <GuidelineDetail
              key={guideline.id}
              guideline={guideline}
              onViewSource={onViewSource}
              onViewCriterion={onViewCriterion}
              onViewProvenance={onViewProvenance}
            />
          ))}
        </div>
      </aside>
    </div>
  );
}
