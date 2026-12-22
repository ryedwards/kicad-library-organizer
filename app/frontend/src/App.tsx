import { NavLink, Route, Routes } from "react-router-dom";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  LayoutDashboard, Cpu, PlusCircle, Inbox, FolderKanban, Blocks, GitBranch, Settings, Sun, Moon, Monitor, Sigma, GitMerge, ChevronsUpDown,
} from "lucide-react";
import { LibraryDialog } from "./components/LibrarySwitcher";
import { Welcome, useSetup } from "./components/Setup";
import { api, Summary } from "./api";
import { useTheme } from "./theme";
import { cx } from "./components/ui";
import Dashboard from "./pages/Dashboard";
import PartsPage from "./pages/Parts";
import PartDetail from "./pages/PartDetail";
import NewPart from "./pages/NewPart";
import Passives from "./pages/Passives";
import ImportInbox from "./pages/ImportInbox";
import Projects from "./pages/Projects";
import BlocksPage from "./pages/Blocks";
import GitPage from "./pages/Git";
import SettingsPage from "./pages/Settings";
import Duplicates from "./pages/Duplicates";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/parts", label: "Parts", icon: Cpu },
  { to: "/new", label: "New Part", icon: PlusCircle },
  { to: "/passives", label: "Passives", icon: Sigma },
  { to: "/import", label: "Import Inbox", icon: Inbox },
  { to: "/duplicates", label: "Duplicates", icon: GitMerge },
  { to: "/projects", label: "Projects & BOM", icon: FolderKanban },
  { to: "/blocks", label: "Design Blocks", icon: Blocks },
  { to: "/git", label: "Git & Sharing", icon: GitBranch },
  { to: "/settings", label: "KiCad & Settings", icon: Settings },
];

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const opts = [
    { id: "light", icon: Sun },
    { id: "system", icon: Monitor },
    { id: "dark", icon: Moon },
  ] as const;
  return (
    <div className="flex rounded-lg bg-zinc-200/70 p-0.5 dark:bg-zinc-800">
      {opts.map((o) => (
        <button key={o.id} title={o.id} onClick={() => setTheme(o.id)}
          className={cx("rounded-md p-1.5", theme === o.id ? "bg-white shadow-sm dark:bg-zinc-950" : "text-zinc-500")}>
          <o.icon className="size-3.5" />
        </button>
      ))}
    </div>
  );
}

export default function App() {
  const { data: setup } = useSetup();
  if (setup && !setup.library.valid) return <main className="scroll-thin h-full overflow-y-auto"><Welcome /></main>;
  return <Shell />;
}

function Shell() {
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const dups = Math.round((s?.health.issue_counts.duplicate ?? 0) / 2);
  const { data: g } = useQuery({ queryKey: ["git"], queryFn: () => api.get<any>("/api/git/status"), refetchInterval: 15000 });
  const changes = g?.files?.length ?? 0;
  const { data: up } = useQuery({ queryKey: ["app-update"], queryFn: () => api.get<{ behind: number }>("/api/app/update"), staleTime: 3600_000, refetchInterval: 6 * 3600_000 });
  const [switching, setSwitching] = useState(false);
  return (
    <div className="flex h-full">
      <aside className="flex w-56 shrink-0 flex-col border-r border-zinc-200 bg-zinc-100/60 dark:border-zinc-800 dark:bg-zinc-900/60">
        <button onClick={() => setSwitching(true)} title={s ? `${s.lib_dir}\nClick to switch library` : "Switch library"}
          className="group mx-2 my-2 flex items-center gap-2.5 rounded-lg px-2 py-2 text-left hover:bg-zinc-200/60 dark:hover:bg-zinc-800/60">
          <div className="grid size-8 shrink-0 place-items-center rounded-lg bg-emerald-600 font-bold text-white shadow">K</div>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate font-semibold">{s?.library.name ?? "Library"}</div>
            <div className="truncate text-[11px] text-zinc-500">{s ? `${s.lib_dir.split(/[\\/]/).filter(Boolean).pop()} · ${s.health.parts} parts` : "…"}</div>
          </div>
          <ChevronsUpDown className="size-4 shrink-0 text-zinc-400 group-hover:text-zinc-600 dark:group-hover:text-zinc-300" />
        </button>
        {switching && <LibraryDialog onClose={() => setSwitching(false)} />}
        <nav className="flex-1 space-y-0.5 px-2">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => cx("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm",
                isActive ? "bg-white font-medium text-emerald-700 shadow-sm dark:bg-zinc-800 dark:text-emerald-400" : "text-zinc-600 hover:bg-zinc-200/60 dark:text-zinc-400 dark:hover:bg-zinc-800/60")}>
              <n.icon className="size-4" />
              <span className="flex-1">{n.label}</span>
              {n.to === "/git" && changes > 0 && <span className="rounded-full bg-amber-500 px-1.5 text-[10px] font-semibold text-white">{changes}</span>}
              {n.to === "/settings" && (up?.behind ?? 0) > 0 && <span title="A new version of KiLO is available" className="rounded-full bg-emerald-600 px-1.5 text-[10px] font-semibold text-white">update</span>}
              {n.to === "/duplicates" && dups > 0 && <span className="rounded-full bg-red-500 px-1.5 text-[10px] font-semibold text-white">{dups}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center justify-between border-t border-zinc-200 px-4 py-3 dark:border-zinc-800">
          <span className="text-[11px] text-zinc-500">{g?.info?.branch ? `⎇ ${g.info.branch}` : ""}</span>
          <ThemeToggle />
        </div>
      </aside>
      <main className="scroll-thin min-w-0 flex-1 overflow-y-auto">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/parts" element={<PartsPage />} />
          <Route path="/parts/:ipn" element={<PartDetail />} />
          <Route path="/new" element={<NewPart />} />
          <Route path="/passives" element={<Passives />} />
          <Route path="/import" element={<ImportInbox />} />
          <Route path="/duplicates" element={<Duplicates />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/blocks" element={<BlocksPage />} />
          <Route path="/git" element={<GitPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Routes>
      </main>
    </div>
  );
}

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-[1400px] px-6 py-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-zinc-500">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2">{actions}</div>
      </div>
      {children}
    </div>
  );
}
