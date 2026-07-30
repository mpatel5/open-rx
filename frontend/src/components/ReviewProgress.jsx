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
  return (
    <div className="review-progress" role="status" aria-live="polite">
      <p className="review-progress-lead">Reviewing your medications...</p>
      <ul className="review-progress-list">
        {REVIEW_STEPS.map((label, index) => {
          const done = index < completedCount;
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
