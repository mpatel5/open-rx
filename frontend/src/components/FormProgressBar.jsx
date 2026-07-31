/**
 * Polished intake progress bar shared across patient form flows.
 */
export default function FormProgressBar({
  title,
  phaseLabel,
  percent = 0,
  detail = null,
  ariaLabel = null,
}) {
  const safePercent = Math.max(0, Math.min(100, Number(percent) || 0));
  const status = ariaLabel || `${title}: ${phaseLabel}`;

  return (
    <div
      className="review-form-progress"
      role="progressbar"
      aria-label={status}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow={safePercent}
    >
      <div className="review-form-progress-meta">
        <span>{title}</span>
        <span>{phaseLabel}</span>
      </div>
      <div className="review-form-progress-track" aria-hidden="true">
        <span style={{ width: `${safePercent}%` }} />
      </div>
      {detail ? <p>{detail}</p> : null}
    </div>
  );
}
