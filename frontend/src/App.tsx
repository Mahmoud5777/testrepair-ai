import { Activity, FolderGit2, History, LayoutDashboard, Moon, Plus, Settings2, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { AnalysisDetail } from "./AnalysisDetail";
import { DashboardPage } from "./Dashboard";
import { HistoryPage, ProjectsPage } from "./History";
import { NewAnalysis } from "./NewAnalysis";
import { SettingsPage } from "./Settings";
import { Empty } from "./components";

const routes = [
  { to: "/", label: "Vue d’ensemble", icon: LayoutDashboard },
  { to: "/new", label: "Nouvelle analyse", icon: Plus },
  { to: "/history", label: "Historique", icon: History },
  { to: "/projects", label: "Projets", icon: FolderGit2 },
  { to: "/settings", label: "Paramètres", icon: Settings2 },
];

type Theme = "light" | "dark";

function initialTheme(): Theme {
  const saved = localStorage.getItem("testrepair-theme");
  if (saved === "light" || saved === "dark") return saved;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function App() {
  const [theme, setTheme] = useState(initialTheme);
  const { pathname } = useLocation();
  const main = useRef<HTMLElement>(null);
  const previousPath = useRef(pathname);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("testrepair-theme", theme);
  }, [theme]);
  useEffect(() => {
    if (previousPath.current === pathname) return;
    previousPath.current = pathname;
    main.current?.focus();
    window.scrollTo(0, 0);
  }, [pathname]);
  return <div className="app-shell">
    <a href="#main" className="skip-link">Aller au contenu</a>
    <aside className="sidebar">
      <Link className="brand" to="/" aria-label="TestRepair AI, accueil">
        <span className="brand-mark"><Activity size={22} strokeWidth={2.1} /></span>
        <span>TestRepair <b>AI</b></span>
      </Link>
      <nav className="nav" aria-label="Navigation principale">
        {routes.map(({ to, label, icon: Icon }) =>
          <NavLink key={to} to={to} end={to === "/"}><Icon size={19} aria-hidden="true" /><span>{label}</span></NavLink>
        )}
      </nav>
      <button className="theme-button" type="button" aria-label={theme === "dark" ? "Activer le thème clair" : "Activer le thème sombre"}
        onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
        {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
        <span>{theme === "dark" ? "Thème clair" : "Thème sombre"}</span>
      </button>
    </aside>
    <main id="main" ref={main} tabIndex={-1} className="main">
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/new" element={<NewAnalysis />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/analyses/:id/:view?" element={<AnalysisDetail />} />
        <Route path="*" element={<Empty title="Page introuvable" action={<Link className="button secondary" to="/">Retour à l’accueil</Link>} />} />
      </Routes>
    </main>
  </div>;
}
