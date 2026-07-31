import { createContext, useContext } from "react";

const ClinicianReviewNavContext = createContext({
  hasActiveReview: false,
  hasCompletedReview: false,
  activeReviewScreen: null,
  items: [],
  onNavigate: null,
});

export function ClinicianReviewNavProvider({ value, children }) {
  return (
    <ClinicianReviewNavContext.Provider value={value}>
      {children}
    </ClinicianReviewNavContext.Provider>
  );
}

export function useClinicianReviewNav() {
  return useContext(ClinicianReviewNavContext);
}
