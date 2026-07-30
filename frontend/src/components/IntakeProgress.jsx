function IntakeProgress({
  label,
  current,
  total,
  percent = 0,
  detail = null,
}) {
  const safeTotal = Math.max(1, Number(total) || 1);
  const safeCurrent = Math.min(Math.max(1, Number(current) || 1), safeTotal);
  const safePercent = Math.max(0, Math.min(100, Number(percent) || 0));
  const status = detail
    ? `${label}. ${detail}. ${safeCurrent} of ${safeTotal}.`
    : `${label}. ${safeCurrent} of ${safeTotal}.`;

  return (
    <div className="intake-progress" role="status" aria-live="polite" aria-label={status}>
      <div className="intake-progress-meta">
        <span className="intake-progress-label">{label}</span>
        <span className="intake-progress-count">
          {safeCurrent} of {safeTotal}
          {detail ? ` · ${detail}` : ""}
        </span>
      </div>
      <div className="intake-progress-track" aria-hidden="true">
        <div className="intake-progress-fill" style={{ width: `${safePercent}%` }} />
      </div>
    </div>
  );
}

export default IntakeProgress;
