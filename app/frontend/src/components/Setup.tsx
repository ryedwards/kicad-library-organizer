import { ReactNode, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Circle, AlertTriangle, FolderOpen, Plug, MonitorSmartphone, X } from "lucide-react";
import { api } from "../api";
import { Button, Card, ErrorBox, cx } from "./ui";
import { CloneLibrary, LibInfo, LibraryDialog, NewLibrary, SwitchingNotice, kplPost, useSwitchLibrary } from "./LibrarySwitcher";

export type SetupState = {
  library: LibInfo; default_library_url: string; clone_parent: string; git: boolean; git_lfs: boolean;
  kicad: { cli: boolean; version: string; config: boolean; connected: boolean; running?: boolean };
  shortcuts: boolean | null; locked_by: string | null; kicad_names_taken?: string[];
};

export const useSetup = () => useQuery({ queryKey: ["setup"], queryFn: () => api.get<SetupState>("/api/setup") });

const DISMISS_KEY = "kpl.setup.dismissed";

/** True when every first-run step is done (or the checklist was dismissed). */
export function setupDone(s?: SetupState) {
  if (!s) return true;
  if (localStorage.getItem(DISMISS_KEY) === "1") return true;
  return s.library.valid && s.kicad.connected && s.shortcuts !== false;
}

function Step({ done, warn, title, children }: { done: boolean; warn?: boolean; title: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3 py-3">
      {done ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-500" />
        : warn ? <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-500" />
        : <Circle className="mt-0.5 size-5 shrink-0 text-zinc-300 dark:text-zinc-600" />}
      <div className="min-w-0 flex-1">
        <div className={cx("text-sm font-medium", done && "text-zinc-500")}>{title}</div>
        {children && <div className="mt-1.5 text-sm">{children}</div>}
      </div>
    </li>
  );
}

/** First-run checklist: get a library, connect KiCad, add shortcuts. Every step is one button. */
export function SetupChecklist({ onDismiss }: { onDismiss?: () => void }) {
  const qc = useQueryClient();
  const { data: s } = useSetup();
  const [pick, setPick] = useState(false);
  const [how, setHow] = useState<"new" | "clone">("new");
  const { sw, waiting } = useSwitchLibrary(() => window.location.reload());
  const refresh = () => { qc.invalidateQueries({ queryKey: ["setup"] }); qc.invalidateQueries({ queryKey: ["kicad"] }); };
  const connect = useMutation({ mutationFn: () => api.post("/api/kicad/connect", { kpl_only: false }), onSuccess: refresh });
  const shortcuts = useMutation({ mutationFn: () => kplPost("/api/app/shortcuts"), onSuccess: refresh });
  if (!s) return null;
  if (waiting) return <div className="p-2"><SwitchingNotice r={waiting} /></div>;
  const lib = s.library;
  return (
    <div>
      <ol className="divide-y divide-zinc-100 dark:divide-zinc-800">
        <Step done={lib.valid} title={lib.valid ? `Library: ${lib.name ?? "ready"} (${lib.parts} parts)` : "Get the parts library"}>
          {lib.valid ? <span className="font-mono text-xs text-zinc-500">{lib.path}</span> : (
            <div className="space-y-3">
              <div className="text-zinc-500">
                KiLO keeps its parts in a library folder of their own, usually a git repository you share with your team.
              </div>
              <div className="flex flex-wrap gap-2">
                {([["new", "Start a new library"], ["clone", "Clone my team's library"]] as const).map(([k, l]) => (
                  <Button key={k} size="sm" variant={how === k ? "primary" : undefined} onClick={() => setHow(k)}>{l}</Button>))}
                <Button size="sm" icon={<FolderOpen className="size-4" />} onClick={() => setPick(true)}>Open a folder I already have…</Button>
              </div>
              {how === "new" && <NewLibrary parent={s.clone_parent} taken={s.kicad_names_taken} onCreated={(l) => sw.mutate(l.path)} />}
              {how === "clone" && (s.git ? <>
                <div className="text-xs text-zinc-500">It goes into <code>{s.clone_parent}</code>.</div>
                <CloneLibrary defaultUrl={s.default_library_url} onCloned={(l) => sw.mutate(l.path)} /></>
                : <div className="text-amber-600">Install <a className="underline" href="https://git-scm.com/download/win" target="_blank" rel="noreferrer">Git for Windows</a> to clone the library, then reload this page.</div>)}
              <ErrorBox error={sw.error} />
            </div>
          )}
        </Step>
        <Step done={s.git && s.git_lfs} warn={!s.git || !s.git_lfs} title={s.git ? (s.git_lfs ? "Git is installed" : "Git LFS is missing") : "Git isn't installed"}>
          {!(s.git && s.git_lfs) && (
            <span className="text-zinc-500">
              Needed to get library updates, share parts, and download 3D models. Install{" "}
              <a className="underline" href="https://git-scm.com/download/win" target="_blank" rel="noreferrer">Git for Windows</a> (it includes Git LFS), then restart KiLO.
            </span>
          )}
        </Step>
        <Step done={s.kicad.connected} warn={!s.kicad.cli} title={s.kicad.connected ? `KiCad ${s.kicad.version} is connected to KiLO` : "Connect KiCad"}>
          {!s.kicad.connected && (!s.kicad.cli ? (
            <span className="text-zinc-500">KiCad wasn't found. Install <a className="underline" href="https://www.kicad.org/download/" target="_blank" rel="noreferrer">KiCad 10</a>, open it once, then reload this page.</span>
          ) : !s.kicad.config ? (
            <span className="text-zinc-500">Open KiCad once so it creates its settings, then reload this page.</span>
          ) : (
            <div className="space-y-2">
              <div className="text-zinc-500">Adds the library's symbols, footprints and design blocks to KiCad's symbol and footprint choosers. Your KiCad settings are backed up first.</div>
              <Button variant="primary" icon={<Plug className="size-4" />} disabled={!lib.valid} loading={connect.isPending} onClick={() => connect.mutate()}>Connect KiCad</Button>
              {!lib.valid && <div className="text-xs text-zinc-500">Get the library first.</div>}
              {s.kicad.running && <div className="text-xs text-amber-600">KiCad is open: restart it afterwards.</div>}
              <ErrorBox error={connect.error} />
            </div>
          ))}
        </Step>
        {s.shortcuts !== null && (
          <Step done={s.shortcuts} title={s.shortcuts ? "Desktop and Start-menu shortcuts added" : "Add shortcuts (optional)"}>
            {!s.shortcuts && (
              <div className="space-y-2">
                <div className="text-zinc-500">Start KiLO from the Desktop or Start menu instead of <code>kilo.cmd</code>.</div>
                <Button icon={<MonitorSmartphone className="size-4" />} loading={shortcuts.isPending} onClick={() => shortcuts.mutate()}>Add shortcuts</Button>
                <ErrorBox error={shortcuts.error} />
              </div>
            )}
          </Step>
        )}
      </ol>
      {onDismiss && (
        <div className="mt-2 text-right">
          <button className="text-xs text-zinc-500 hover:underline" onClick={() => { localStorage.setItem(DISMISS_KEY, "1"); onDismiss(); }}>Hide this checklist</button>
        </div>
      )}
      {pick && <LibraryDialog onClose={() => setPick(false)} />}
    </div>
  );
}

/** Whole-screen welcome when there's no library yet: nothing else in the app works without one. */
export function Welcome() {
  return (
    <div className="grid min-h-full place-items-center p-6">
      <div className="w-full max-w-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="grid size-10 place-items-center rounded-xl bg-emerald-600 text-lg font-bold text-white shadow">K</div>
          <div>
            <h1 className="text-xl font-semibold">Welcome to KiLO</h1>
            <div className="text-sm text-zinc-500">A few steps and you're ready. Each one is a button.</div>
          </div>
        </div>
        <Card><SetupChecklist /></Card>
      </div>
    </div>
  );
}

/** Dashboard card shown until setup is complete or hidden. */
export function SetupCard() {
  const { data } = useSetup();
  const [, force] = useState(0);
  if (setupDone(data)) return null;
  return (
    <Card title="Finish setting up KiLO" className="mb-4"
      actions={<button title="Hide" className="rounded p-1 text-zinc-400 hover:text-zinc-700" onClick={() => { localStorage.setItem(DISMISS_KEY, "1"); force((n) => n + 1); }}><X className="size-4" /></button>}>
      <SetupChecklist onDismiss={() => force((n) => n + 1)} />
    </Card>
  );
}
