function SaveReviewPrompt({ onCreateAccount, onDismiss }) {
  return (
    <div className="save-review-prompt" role="dialog" aria-labelledby="save-review-title">
      <div className="save-review-prompt__card">
        <p className="save-review-prompt__kicker">Save this review?</p>
        <h3 id="save-review-title" className="save-review-prompt__title">
          Create a free account to keep your work
        </h3>
        <p className="muted save-review-prompt__body">
          Save your medication reviews, chats, reports, and uploaded documents across devices.
        </p>
        <div className="save-review-prompt__actions">
          <button type="button" className="primary-button" onClick={onCreateAccount}>
            Create free account
          </button>
          <button type="button" className="link-button" onClick={onDismiss}>
            Not now
          </button>
        </div>
      </div>
    </div>
  );
}

export default SaveReviewPrompt;
