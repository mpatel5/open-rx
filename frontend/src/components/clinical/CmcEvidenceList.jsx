export default function CmcEvidenceList({ items = [] }) {
  if (!items?.length) {
    return <p className="muted">No linked sources.</p>;
  }

  return (
    <ul className="cmc-evidence-list">
      {items.map((item) => (
        <li key={item.id || `${item.label}-${item.url || "text"}`}>
          <div className="cmc-evidence-item">
            {item.url ? (
              <a href={item.url} target="_blank" rel="noreferrer">
                {item.label}
              </a>
            ) : (
              <span>{item.chart ? `${item.label} (patient chart)` : item.label}</span>
            )}
            {item.section ? <span className="cmc-evidence-section"> · {item.section}</span> : null}
            {item.relationship === "supporting" ? (
              <span className="cmc-evidence-relationship"> · Supporting</span>
            ) : null}
          </div>
          {item.excerpt ? (
            <p className="cmc-evidence-excerpt muted">{item.excerpt}</p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
