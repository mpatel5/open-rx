import assert from "node:assert/strict";
import test from "node:test";

import { patientFacingError } from "./patientFacingError.js";

test("patientFacingError hides developer connection instructions", () => {
  const message = patientFacingError(
    new Error("Could not reach the OpenRx API. Is the backend running? (uvicorn backend.api:app)")
  );
  assert.equal(
    message,
    "We couldn't connect to OpenRx. Your answers are still here — check your connection and try again."
  );
  assert.equal(message.includes("uvicorn"), false);
});

test("patientFacingError preserves useful validation messages", () => {
  assert.equal(
    patientFacingError(new Error("Select at least one medication.")),
    "Select at least one medication."
  );
});
