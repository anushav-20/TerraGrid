import { useEffect } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { track } from "../lib/api";
import { useAuth } from "../lib/auth";

const NAV = [
  { to: "/", label: "Explorer" },
  { to: "/dashboard", label: "Dashboard" },
  { to: "/assistant", label: "AI Assistant" },
  { to: "/data", label: "Data" },
  { to: "/team", label: "Team" },
];

export default function Layout() {
  const { me, signOut } = useAuth();
  const location = useLocation();

  useEffect(() => {
    track("page_view", { path: location.pathname });
  }, [location.pathname]);

  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-[2000] focus:rounded focus:bg-white focus:p-2">
        Skip to content
      </a>
      <header className="sticky top-0 z-[1000] border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-2">
          <div className="flex items-center gap-2 font-bold text-teal-800">
            <img src="/favicon.svg" alt="" className="h-7 w-7" />
            <span>TerraGrid</span>
          </div>
          <div className="ml-auto flex items-center gap-2 text-sm">
            <span className="hidden text-slate-600 sm:inline">
              {me?.org_name} · <span className="capitalize">{me?.role}</span>
            </span>
            <button onClick={signOut} className="rounded-lg px-3 py-2 text-slate-600 hover:bg-slate-100">Sign out</button>
          </div>
        </div>
        {/* Horizontal scrolling tab bar works on phones without a hamburger menu. */}
        <nav aria-label="Main" className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-2 pb-1">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                `whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium ${
                  isActive ? "bg-teal-50 text-teal-800" : "text-slate-600 hover:bg-slate-100"
                }`
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-3 py-4 sm:px-4">
        <Outlet />
      </main>
    </div>
  );
}
