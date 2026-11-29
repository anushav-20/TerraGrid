import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useNavigate, useSearchParams } from "react-router-dom";
import { post } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import Layout from "./components/Layout";
import { Alert, Spinner } from "./components/ui";
import Login from "./pages/Login";
import Explorer from "./pages/Explorer";
import Dashboard from "./pages/Dashboard";
import Assistant from "./pages/Assistant";
import Data from "./pages/Data";
import Team from "./pages/Team";

function AcceptInvite() {
  const [params] = useSearchParams();
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    post<{ access_token: string }>("/api/team/invitations/accept", { token: params.get("token") })
      .then((r) => signIn(r.access_token))
      .then(() => navigate("/"))
      .catch((e: Error) => setError(e.message));
  }, [params, signIn, navigate]);
  return error ? <Alert>{error}</Alert> : <Spinner />;
}

function Routed() {
  const { me, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!me) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Explorer />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="data" element={<Data />} />
        <Route path="team" element={<Team />} />
        <Route path="accept-invite" element={<AcceptInvite />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routed />
      </BrowserRouter>
    </AuthProvider>
  );
}
