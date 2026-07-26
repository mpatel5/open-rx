import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../lib/authContext";
import ProtectedRoute from "../components/auth/ProtectedRoute";
import App from "../App";
import SignIn from "../screens/SignIn";
import AuthForgotPassword from "../screens/AuthForgotPassword";
import AuthResetPassword from "../screens/AuthResetPassword";
import AuthVerifyEmail from "../screens/AuthVerifyEmail";
import AccessDenied from "../screens/AccessDenied";
import KnowledgeManagementHome from "../screens/KnowledgeManagementHome";

export default function AppRouter() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/sign-in/forgot-password" element={<AuthForgotPassword />} />
          <Route path="/sign-in/reset-password" element={<AuthResetPassword />} />
          <Route path="/sign-in/verify-email" element={<AuthVerifyEmail />} />
          <Route path="/access-denied" element={<AccessDenied />} />
          <Route
            path="/knowledge-management/*"
            element={(
              <ProtectedRoute requireKnowledge>
                <KnowledgeManagementHome />
              </ProtectedRoute>
            )}
          />
          <Route path="/*" element={<App />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
