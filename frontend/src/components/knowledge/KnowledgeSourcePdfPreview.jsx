import { knowledgeSourcePdfUrl } from "../../lib/knowledgeManagementApi";

export default function KnowledgeSourcePdfPreview({ sourceId, title, onClose }) {
  if (!sourceId) return null;

  const pdfUrl = knowledgeSourcePdfUrl(sourceId);

  return (
    <div className="km-pdf-preview-backdrop" role="presentation" onClick={onClose}>
      <div
        className="km-pdf-preview"
        role="dialog"
        aria-label={title ? `PDF preview: ${title}` : "PDF preview"}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="km-pdf-preview-header">
          <div>
            <p className="km-muted">PDF preview</p>
            <h2>{title || sourceId}</h2>
          </div>
          <div className="km-pdf-preview-actions">
            <a className="km-button" href={pdfUrl} target="_blank" rel="noreferrer">
              Open in new tab
            </a>
            <button className="km-button" type="button" onClick={onClose}>
              Close
            </button>
          </div>
        </div>
        <iframe className="km-pdf-preview-frame" src={pdfUrl} title={title || sourceId} />
      </div>
    </div>
  );
}
