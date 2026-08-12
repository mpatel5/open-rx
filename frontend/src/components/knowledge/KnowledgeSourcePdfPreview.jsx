import { useEffect } from "react";
import { knowledgeSourcePdfUrl } from "../../lib/knowledgeManagementApi";

export default function KnowledgeSourcePdfPreview({ sourceId, title, onClose }) {
  useEffect(() => {
    function handleKeyDown(event) {
      if (sourceId && event.key === "Escape") {
        event.stopImmediatePropagation();
        onClose();
      }
    }
    document.addEventListener("keydown", handleKeyDown, true);
    return () => document.removeEventListener("keydown", handleKeyDown, true);
  }, [onClose, sourceId]);

  if (!sourceId) return null;

  const pdfUrl = knowledgeSourcePdfUrl(sourceId);

  return (
    <div className="km-pdf-preview-backdrop" role="presentation" onClick={onClose}>
      <div
        className="km-pdf-preview"
        role="dialog"
        aria-modal="true"
        aria-label={title ? `PDF preview: ${title}` : "PDF preview"}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="km-pdf-preview-header">
          <div className="km-pdf-preview-title">
            <span className="km-pdf-mark" aria-hidden="true">PDF</span>
            <div>
              <p className="km-eyebrow">Source document</p>
              <h2>{title || sourceId}</h2>
            </div>
          </div>
          <div className="km-pdf-preview-actions">
            <a className="km-button" href={pdfUrl} target="_blank" rel="noreferrer">
              Open in new tab <span aria-hidden="true">↗</span>
            </a>
            <button className="km-icon-button" type="button" onClick={onClose} aria-label="Close PDF preview">
              ×
            </button>
          </div>
        </div>
        <iframe className="km-pdf-preview-frame" src={pdfUrl} title={title || sourceId} />
      </div>
    </div>
  );
}
