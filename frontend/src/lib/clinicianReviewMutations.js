/** Per-review write serialization and draft suppression during completion. */

const reviewWriteChains = new Map();
const draftingBlockedReviewIds = new Set();

export function blockReviewDrafting(reviewId) {
  if (reviewId) draftingBlockedReviewIds.add(reviewId);
}

export function unblockReviewDrafting(reviewId) {
  if (reviewId) draftingBlockedReviewIds.delete(reviewId);
}

export function isReviewDraftingBlocked(reviewId) {
  return Boolean(reviewId && draftingBlockedReviewIds.has(reviewId));
}

export function runSerializedReviewMutation(reviewId, operation) {
  const key = reviewId || "__global__";
  const previous = reviewWriteChains.get(key) || Promise.resolve();
  const next = previous
    .catch(() => {})
    .then(operation);
  reviewWriteChains.set(key, next);
  return next.finally(() => {
    if (reviewWriteChains.get(key) === next) {
      reviewWriteChains.delete(key);
    }
  });
}

export function resetReviewMutationState() {
  reviewWriteChains.clear();
  draftingBlockedReviewIds.clear();
}
