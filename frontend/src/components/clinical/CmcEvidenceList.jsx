export default function CmcEvidenceList({ items = [] }) {
  if (!items?.length) {
    return <p className="muted">No linked sources.</p>;
  }

  return (
    <ul className="cmc-evidence-list">
      {items.map((item, index) => {
        const label = typeof item?.label === "string" ? item.label : "Source";
        const url = typeof item?.url === "string" ? item.url : null;
        const section = typeof item?.section === "string" ? item.section : null;
        const excerpt = typeof item?.excerpt === "string" ? item.excerpt : null;
        return (
        <li key={item.id || `${label}-${url || "text"}-${index}`}>
          <div className="cmc-evidence-item">
            {url ? (
              <a href={url} target="_blank" rel="noreferrer">
                {label}
              </a>
            ) : (
              <span>{item.chart ? `${label} (patient chart)` : label}</span>
            )}
            {section ? <span className="cmc-evidence-section"> · {section}</span> : null}
            {item.relationship === "supporting" ? (
              <span className="cmc-evidence-relationship"> · Supporting</span>
            ) : null}
          </div>
          {excerpt ? (
            <p className="cmc-evidence-excerpt muted">{excerpt}</p>
          ) : null}
        </li>
        );
      })}
    </ul>
  );
}
