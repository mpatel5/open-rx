import { useMemo } from "react";
import { useNavigate, useParams } from "react-router-dom";
import ScreeningSessionFlow from "../components/substance/ScreeningSessionFlow.jsx";
import { loadScreeningSessionAccess, usesFullScreenStepper } from "../lib/substanceScreening";

export default function PatientScreeningSession() {
  const { instrumentId, sessionId } = useParams();
  const navigate = useNavigate();
  const access = useMemo(
    () => loadScreeningSessionAccess(sessionId),
    [sessionId],
  );

  if (!instrumentId || !sessionId || !access?.ownerToken) {
    return (
      <div className="patient-report">
        <p className="muted">This screening session is unavailable.</p>
        <button type="button" className="secondary-button" onClick={() => navigate("/")}>
          Return home
        </button>
      </div>
    );
  }

  return (
    <div className="screening-flow-overlay screening-flow-overlay--route">
      <ScreeningSessionFlow
        instrumentId={instrumentId}
        sessionId={sessionId}
        ownerToken={access.ownerToken}
        presentation={access.presentation}
        mode={usesFullScreenStepper() ? "fullscreen" : "modal"}
        onClose={() => navigate(-1)}
        onCompleted={() => navigate(-1)}
      />
    </div>
  );
}
