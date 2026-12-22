import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FolderOpen, GitBranch, Library, X, XCircle, ArrowRightLeft, Loader2, Download } from "lucide-react";
import { api } from "../api";
import { Badge, Button, ErrorBox, Input, cx } from "./ui";

export type LibInfo = {
  path: string; exists: boolean; valid: boolean; name: string | null; parts: number; symbol_libs: number;
  footprints: number; has_config: boolean; git: boolean; current: boolean; problem: string | null;
};
export type LibState = { current: LibInfo; recent: LibInfo[]; locked_by: string | null; can_relaunch: boolean };
export type SwitchResult = { switched: boolean; relaunching: boolean; library: LibInfo; kicad: null | { backup?: string; running?: boolean; error?: string } };

export const useLibrary = () => useQuery({ queryKey: ["library"], queryFn: () => api.get<LibState>("/api/library") });

/** POST with the X-KiLO header (the server refuses state-changing app calls from other web pages without it). */
export async function kplPost<T>(url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-KiLO": "1" }, body: JSON.stringify(body ?? {}) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
  return r.json();
}

export const folderName = (p: string) => p.split(/[\\/]/).filter(Boolean).pop() ?? p;

function LibLine({ l }: { l: LibInfo }) {
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-2 text-sm font-medium">
        <span className="truncate">{l.name ? `${l.name} · ${folderName(l.path)}` : folderName(l.path)}</span>
        {l.git && <GitBranch className="size-3.5 shrink-0 text-zinc-400" />}
      </div>
      <div className="truncate text-xs text-zinc-500" title={l.path}>{l.path}</div>
      <div className="text-xs text-zinc-500">
        {l.valid ? `${l.parts} parts · ${l.symbol_libs} symbol libs · ${l.footprints} footprints` : <span className="text-red-500">{l.problem}</span>}
      </div>
    </div>
  );
}

/** Switch library: the server saves it, re-points KiCad and relaunches itself; then the page reloads on the new one. */
export function useSwitchLibrary(onUnchanged?: () => void) {
  const [waiting, setWaiting] = useState<SwitchResult | null>(null);
  const sw = useMutation({
    mutationFn: (p: string) => kplPost<SwitchResult>("/api/library/switch", { path: p }),
    onSuccess: (r) => { if (r.switched) setWaiting(r); else onUnchanged?.(); },  // unchanged: it's already the current library
  });
  // after a relaunch, wait for the new server to answer with the new library, then reload everything
  useEffect(() => {
    if (!waiting?.relaunching) return;
    const want = waiting.library.path.toLowerCase().replace(/[\\/]+$/, "");
    let stop = false;
    const tick = async () => {
      try {
        const r = await fetch("/api/ping").then((x) => x.json());
        if (String(r.lib_dir).toLowerCase().replace(/[\\/]+$/, "") === want) { window.location.reload(); return; }
      } catch { /* server restarting */ }
      if (!stop) setTimeout(tick, 700);
    };
    const t = setTimeout(tick, 1200);
    return () => { stop = true; clearTimeout(t); };
  }, [waiting]);
  return { sw, waiting };
}

export function SwitchingNotice({ r }: { r: SwitchResult }) {
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center gap-2 font-medium">
        {r.relaunching ? <Loader2 className="size-4 animate-spin text-emerald-600" /> : <CheckCircle2 className="size-4 text-emerald-500" />}
        {r.relaunching ? `Restarting KiLO on ${folderName(r.library.path)}…` : `Saved. Restart KiLO to open ${folderName(r.library.path)}.`}
      </div>
      {r.kicad?.error && <div className="text-red-500">KiCad wasn't updated: {r.kicad.error}. Use Connect to KiCad on the Settings page.</div>}
      {r.kicad && !r.kicad.error && (
        <div className="text-zinc-500">KiCad now points at this library (backup saved).{r.kicad.running && " KiCad is running: restart it to pick up the change."}</div>
      )}
      {!r.kicad && <div className="text-zinc-500">KiCad isn't connected to KiLO, so it wasn't changed.</div>}
    </div>
  );
}

/** Clone a library from a git URL into a folder next to the app, then switch to it. */
export function CloneLibrary({ defaultUrl, onCloned }: { defaultUrl?: string; onCloned: (l: LibInfo) => void }) {
  const [url, setUrl] = useState(defaultUrl ?? "");
  const clone = useMutation({ mutationFn: () => kplPost<LibInfo & { cloned: boolean }>("/api/library/clone", { url }), onSuccess: onCloned });
  return (
    <div>
      <div className="flex gap-2">
        <Input className="flex-1" placeholder="https://github.com/you/your-library.git" value={url} onChange={(e) => setUrl(e.target.value)} />
        <Button variant="primary" icon={<Download className="size-4" />} loading={clone.isPending} disabled={!url.trim()} onClick={() => clone.mutate()}>
          {clone.isPending ? "Cloning…" : "Clone"}
        </Button>
      </div>
      {clone.isPending && <div className="mt-1 text-xs text-zinc-500">Downloading the library, 3D models included. This can take a few minutes. If GitHub asks you to sign in, a window will open.</div>}
      <ErrorBox error={clone.error} />
    </div>
  );
}

/** Start an empty library: name (the KiCad prefix), folder, optional starter passives and CI check. */
export function NewLibrary({ parent, taken = [], onCreated }: { parent?: string; taken?: string[]; onCreated: (l: LibInfo) => void }) {
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState("");
  const [starter, setStarter] = useState(true);
  const [ci, setCi] = useState(true);
  const n = name.trim().toUpperCase();
  const ok = /^[A-Z][A-Z0-9]{1,9}$/.test(n);
  const clash = taken.includes(n);
  const make = useMutation({
    mutationFn: () => kplPost<LibInfo>("/api/library/new", { name: n, title, folder: folder.trim() || `${n.toLowerCase()}-library`, starter, ci }),
    onSuccess: onCreated,
  });
  return (
    <div className="space-y-2">
      <div className="grid gap-2 sm:grid-cols-[8rem_1fr]">
        <Input placeholder="Name, e.g. ACME" value={name} maxLength={10} onChange={(e) => setName(e.target.value.toUpperCase())} />
        <Input placeholder="Title (optional), e.g. ACME parts library" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="text-xs text-zinc-500">
        The name prefixes everything in KiCad: <code>{ok ? n : "ACME"}_Resistors</code>, <code>{ok ? n : "ACME"}_Capacitors</code>,{" "}
        <code>${"{"}{ok ? n : "ACME"}_LIB_DIR{"}"}</code>. Schematics store these names, so choose it once: short, uppercase, and unique to this library.
      </div>
      {clash && <div className="text-xs text-amber-600">KiCad already has libraries starting {n}_. Pick another name so they don't clash.</div>}
      <Input placeholder={`Folder: ${ok ? n.toLowerCase() : "acme"}-library (next to KiLO, in ${parent ?? "its parent folder"}), or a full path`}
        value={folder} onChange={(e) => setFolder(e.target.value)} />
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={starter} onChange={(e) => setStarter(e.target.checked)} />
        <span>Add starter parts <span className="text-zinc-500">(11 common JLC Basic resistors and capacitors, 0402/0603, with KiCad's own symbols and footprints; needs KiCad and the internet, about a minute)</span></span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={ci} onChange={(e) => setCi(e.target.checked)} />
        <span>Add the <b>Library rules</b> check for GitHub <span className="text-zinc-500">(pull requests that break a rule can't merge, once you make it required)</span></span>
      </label>
      <Button variant="primary" icon={<Library className="size-4" />} disabled={!ok || clash} loading={make.isPending} onClick={() => make.mutate()}>
        {make.isPending ? (starter ? "Creating, adding starter parts…" : "Creating…") : "Create library"}
      </Button>
      <ErrorBox error={make.error} />
    </div>
  );
}

/** Pick another library folder; the server saves it, re-points KiCad and relaunches itself, then the page reloads. */
export function LibraryDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { data } = useLibrary();
  const [path, setPath] = useState("");
  const [check, setCheck] = useState<LibInfo | null>(null);
  const { sw, waiting } = useSwitchLibrary(onClose);

  // check the typed path as you go
  useEffect(() => {
    if (!path.trim()) { setCheck(null); return; }
    const t = setTimeout(() => api.post<LibInfo>("/api/library/check", { path }).then(setCheck).catch(() => setCheck(null)), 300);
    return () => clearTimeout(t);
  }, [path]);

  const browse = useMutation({ mutationFn: () => kplPost<{ path: string }>("/api/library/browse"), onSuccess: (r) => r.path && setPath(r.path) });
  const forget = useMutation({ mutationFn: (p: string) => api.post("/api/library/forget", { path: p }), onSuccess: () => qc.invalidateQueries({ queryKey: ["library"] }) });
  const locked = data?.locked_by;
  return (
    <div data-kpl-modal className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={() => !waiting && onClose()}>
      <div className="w-full max-w-xl overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900"
        onMouseDown={(e) => e.stopPropagation()} onKeyDown={(e) => e.key === "Escape" && !waiting && onClose()}>
        <div className="flex items-center gap-3 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
          <Library className="size-5 text-emerald-600" />
          <div className="flex-1 font-semibold">Switch library</div>
          {!waiting && <button onClick={onClose} className="rounded p-1 text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200"><X className="size-4" /></button>}
        </div>

        {waiting ? (
          <div className="p-5"><SwitchingNotice r={waiting} /></div>        ) : (
          <div className="space-y-4 p-4">
            {data && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3 dark:border-emerald-900 dark:bg-emerald-950/20">
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-emerald-700 dark:text-emerald-400">Current</div>
                <LibLine l={data.current} />
              </div>
            )}
            {locked && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-900 dark:bg-amber-950/30">
                The <code>{locked}</code> environment variable pins the library, so it can't be switched here. Remove the variable and restart KiLO.
              </div>
            )}
            {!!data?.recent.length && (
              <div>
                <div className="mb-1 text-xs font-medium text-zinc-500">Recent</div>
                <div className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
                  {data.recent.map((l) => (
                    <div key={l.path} className="flex items-center gap-3 p-2.5">
                      <div className="min-w-0 flex-1"><LibLine l={l} /></div>
                      <Button size="sm" variant="primary" icon={<ArrowRightLeft className="size-3.5" />} disabled={!l.valid || !!locked}
                        loading={sw.isPending && sw.variables === l.path} onClick={() => sw.mutate(l.path)}>Open</Button>
                      <button title="Remove from list" onClick={() => forget.mutate(l.path)} className="rounded p-1 text-zinc-400 hover:text-red-500"><X className="size-3.5" /></button>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div>
              <div className="mb-1 text-xs font-medium text-zinc-500">Another folder</div>
              <div className="flex gap-2">
                <Input className="flex-1" placeholder="C:\path\to\my-library" value={path} onChange={(e) => setPath(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && check?.valid && !check.current && !locked && sw.mutate(check.path)} autoFocus />
                <Button icon={<FolderOpen className="size-4" />} loading={browse.isPending} onClick={() => browse.mutate()}>Browse…</Button>
              </div>
              {check && (
                <div className={cx("mt-2 flex items-start gap-2 rounded-lg border p-2.5", check.valid ? "border-zinc-200 dark:border-zinc-800" : "border-red-200 dark:border-red-900")}>
                  {check.valid ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-500" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-red-500" />}
                  <div className="min-w-0 flex-1"><LibLine l={check} />
                    {check.valid && !check.has_config && <div className="mt-1"><Badge tone="amber">no kpl.yaml: default categories will be used</Badge></div>}
                  </div>
                  {check.valid && (check.current ? <Badge tone="emerald">current</Badge> :
                    <Button size="sm" variant="primary" icon={<ArrowRightLeft className="size-3.5" />} disabled={!!locked}
                      loading={sw.isPending && sw.variables === check.path} onClick={() => sw.mutate(check.path)}>Open</Button>)}
                </div>
              )}
            </div>
            <div>
              <div className="mb-1 text-xs font-medium text-zinc-500">Clone from a git URL</div>
              <CloneLibrary onCloned={(l) => sw.mutate(l.path)} />
            </div>
            <details>
              <summary className="cursor-pointer text-xs font-medium text-zinc-500">Start a new library</summary>
              <div className="mt-2"><NewLibrary onCreated={(l) => sw.mutate(l.path)} /></div>
            </details>
            <ErrorBox error={sw.error || browse.error || forget.error} />
            <p className="text-xs text-zinc-500">
              A library is a folder (usually a git clone) with <code>symbols/</code>, <code>footprints/</code> and <code>3dmodels/</code>.
              Switching restarts KiLO on the new library. If KiCad is connected to KiLO, it's re-pointed too (backup saved first), so restart KiCad afterwards.
              The choice is saved for this computer only.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
