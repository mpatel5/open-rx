import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatClinicianDisplayName } from "./clinicianDisplay.js";

describe("formatClinicianDisplayName", () => {
  it("formats first-last names as Last, F", () => {
    assert.equal(
      formatClinicianDisplayName({ name: "Alice Smith" }),
      "Smith, A"
    );
    assert.equal(
      formatClinicianDisplayName({ name: "JOHN SMITH" }),
      "Smith, J"
    );
  });

  it("handles comma-separated registry names", () => {
    assert.equal(
      formatClinicianDisplayName({ name: "Smith, Alice Marie" }),
      "Smith, A"
    );
  });

  it("returns null when name is missing", () => {
    assert.equal(formatClinicianDisplayName({ email: "dev@openrx.local" }), null);
  });
});
