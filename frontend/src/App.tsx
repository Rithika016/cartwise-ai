import { useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { apiFetch, getStoredToken, setStoredToken } from "./lib/api";
import { CatalogPage } from "./pages/CatalogPage";
import { ChatPage } from "./pages/ChatPage";
import { DashboardPage } from "./pages/DashboardPage";
import { OrdersPage } from "./pages/OrdersPage";

function Shell() {
  const location = useLocation();
  const [token, setToken] = useState<string | null>(getStoredToken());
  const [email, setEmail] = useState("customer@cartwise.ai");
  const [password, setPassword] = useState("CartWise123!");
  const [authError, setAuthError] = useState("");

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      const res = await apiFetch<{ access_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setStoredToken(res.access_token);
      setToken(res.access_token);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Login failed");
    }
  };

  const navLinks = [
    { to: "/", label: "Catalog & Compare" },
    { to: "/chat", label: "AI Assistant" },
    { to: "/orders", label: "Orders & Returns" },
    { to: "/dashboard", label: "Eval & Telemetry" },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3">
          <div className="flex items-center gap-6">
            <span className="text-lg font-bold tracking-tight text-white">
              CartWise <span className="text-indigo-400">AI</span>
            </span>
            <nav className="flex gap-2">
              {navLinks.map((n) => (
                <Link
                  key={n.to}
                  to={n.to}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                    location.pathname === n.to
                      ? "bg-indigo-600 text-white"
                      : "text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {n.label}
                </Link>
              ))}
            </nav>
          </div>
          <div>
            {token ? (
              <button
                onClick={() => {
                  setStoredToken(null);
                  setToken(null);
                }}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
              >
                Sign Out
              </button>
            ) : (
              <span className="text-xs text-amber-400">Sign in to use Chat, Orders & Eval</span>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6">
        {!token && location.pathname !== "/" ? (
          <form
            onSubmit={handleLogin}
            className="mx-auto max-w-md space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-6"
          >
            <h2 className="text-lg font-semibold text-white">Sign in to CartWise AI</h2>
            <p className="text-xs text-slate-400">
              Demo credentials are pre-filled (customer@cartwise.ai / CartWise123!).
            </p>
            {authError && <div className="text-xs text-rose-400">{authError}</div>}
            <input
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <input
              type="password"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="submit"
              className="w-full rounded-lg bg-indigo-600 py-2 text-sm font-medium text-white hover:bg-indigo-500"
            >
              Sign In
            </button>
          </form>
        ) : (
          <Routes>
            <Route path="/" element={<CatalogPage />} />
            <Route path="/chat" element={<ChatPage />} />
            <Route path="/orders" element={<OrdersPage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
          </Routes>
        )}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  );
}
