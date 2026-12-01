import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { RequireAuth, RequireRole } from "./components/RequireAuth";
import Shell from "./components/Shell";
import LaunchedPage from "./pages/LaunchedPage";
import LoginPage from "./pages/LoginPage";
import { routes } from "./routes";
import "./styles.css";
import "./quiz.css";
import "./desk.css";

// Pages and their roles live in routes.tsx; keep this file thin.
export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/lti/launched" element={<LaunchedPage />} />
          <Route element={<RequireAuth />}>
            <Route element={<Shell />}>
              {routes.map((route) => (
                <Route
                  key={route.path}
                  path={route.path}
                  element={<RequireRole roles={route.roles}>{route.element}</RequireRole>}
                />
              ))}
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
