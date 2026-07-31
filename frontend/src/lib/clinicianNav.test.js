import test from "node:test";
import assert from "node:assert/strict";
import {
  CLINICIAN_REVIEW_NAV_ITEMS,
  isClinicianReviewScreen,
  reviewNavActiveIdForScreen,
} from "./clinicianNav.js";

test("review nav maps screens to active ids", () => {
  assert.equal(reviewNavActiveIdForScreen("provider-home"), "mission-control");
  assert.equal(reviewNavActiveIdForScreen("clinical-mission-control"), "mission-control");
  assert.equal(reviewNavActiveIdForScreen("report"), "full-findings");
  assert.equal(reviewNavActiveIdForScreen("note"), "draft-note");
  assert.equal(reviewNavActiveIdForScreen("clinician-home"), null);
});

test("review nav screens are recognized", () => {
  for (const item of CLINICIAN_REVIEW_NAV_ITEMS) {
    assert.equal(isClinicianReviewScreen(item.screen), true);
  }
  assert.equal(isClinicianReviewScreen("clinician-home"), false);
});
