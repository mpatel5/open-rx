const REVIEW_STEPS = [
  "Checking medication interactions",
  "Reviewing dosing recommendations",
  "Evaluating kidney and liver function",
  "Checking for contraindications",
  "Reviewing allergy risks",
  "Looking for duplicate therapies",
  "Reviewing monitoring recommendations",
  "Identifying opportunities to optimize therapy",
];

function ReviewProgress({ completedCount = 0 }) {
  const safeCompleted = Math.max(0, Math.min(REVIEW_STEPS.length, completedCount));
  const percent = Math.round((safeCompleted / REVIEW_STEPS.length) * 100);
  return (
    <div className="review-progress" role="status" aria-live="polite">
      <div className="review-progress-head">
        <div>
          <p className="review-progress-kicker">Medication review</p>
          <p className="review-progress-lead">Reviewing your medications…</p>
        </div>
        <span className="review-progress-percent">{percent}%</span>
      </div>
      <div
        className="review-progress-track"
        role="progressbar"
        aria-label="Medication review progress"
        aria-valuemin="0"
        aria-valuemax="100"
        aria-valuenow={percent}
      >
        <span className="review-progress-fill" style={{ width: `${percent}%` }} />
      </div>
      <ul className="review-progress-list">
        {REVIEW_STEPS.map((label, index) => {
          const done = index < safeCompleted;
          return (
            <li
              key={label}
              className={done ? "review-progress-item review-progress-item--done" : "review-progress-item"}
            >
              <span aria-hidden="true">{done ? "✓" : "○"}</span>
              {label}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default ReviewProgress;
export { REVIEW_STEPS };
