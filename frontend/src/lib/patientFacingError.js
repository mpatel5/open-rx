const CONNECTION_ERROR = /could not reach.*api|failed to fetch|networkerror|load failed/i;

export function patientFacingError(error, fallback = "Something went wrong. Please try again.") {
  const message = String(error?.message || error || "").trim();
  if (!message) return fallback;
  if (CONNECTION_ERROR.test(message)) {
    return "We couldn't connect to OpenRx. Your answers are still here — check your connection and try again.";
  }
  return message;
}
