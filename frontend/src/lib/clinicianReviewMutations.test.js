import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  blockReviewDrafting,
  isReviewDraftingBlocked,
  resetReviewMutationState,
  runSerializedReviewMutation,
  unblockReviewDrafting,
} from "./clinicianReviewMutations.js";

describe("clinicianReviewMutations", () => {
  it("serializes mutations per review id", async () => {
    resetReviewMutationState();
    const order = [];
    const first = runSerializedReviewMutation("review-1", async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
      order.push("first");
    });
    const second = runSerializedReviewMutation("review-1", async () => {
      order.push("second");
    });
    await Promise.all([first, second]);
    assert.deepEqual(order, ["first", "second"]);
  });

  it("blocks drafting while completion is in progress", () => {
    resetReviewMutationState();
    assert.equal(isReviewDraftingBlocked("review-1"), false);
    blockReviewDrafting("review-1");
    assert.equal(isReviewDraftingBlocked("review-1"), true);
    unblockReviewDrafting("review-1");
    assert.equal(isReviewDraftingBlocked("review-1"), false);
  });
});
