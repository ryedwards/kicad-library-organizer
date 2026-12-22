import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plug, Unplug, ShieldCheck, RotateCcw, AlertTriangle, CheckCircle2, XCircle, Library, X, Power, ArrowRightLeft, GitBranch } from "lucide-react";
import { api, Summary } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, ErrorBox, Select, Spinner, SvgView } from "../components/ui";
import { KicadBrowser } from "../components/KicadBrowser";
import { urls } from "../api";
import { LibraryDialog, useLibrary } from "../components/LibrarySwitcher";

export default function SettingsPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["kicad"], queryFn: () => api.get<any>("/api/kicad/status") });
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const [backup, setBackup] = useState("");
  const inval = () => { qc.invalidateQueries({ queryKey: ["kicad"] }); qc.invalidateQueries({ queryKey: ["summary"] }); };
  const connect = useMutation({ mutationFn: (kpl_only: boolean) => api.post("/api/kicad/connect", { kpl_only }), onSuccess: inval });
  const disconnect = useMutation({ mutationFn: () => api.post("/api/kicad/disconnect"), onSuccess: inval });
  const restore = useMutation({ mutationFn: () => api.post("/api/kicad/restore", { name: backup }), onSuccess: inval });
  if (isLoading || !data) return <Spinner />;
  const c = data.current;
  const Row = ({ ok, label, children }: { ok: boolean; label: string; children?: React.ReactNode }) => (
    <div className="flex items-start gap-2 py-1 text-sm">{ok ? <CheckCircle2 className="mt-0.5 size-4 text-emerald-500" /> : <XCircle className="mt-0.5 size-4 text-red-500" />}<div><div>{label}</div>{children && <div className="text-xs text-zinc-500">{children}</div>}</div></div>
  );
  return (
    <Page title="KiCad & settings" subtitle={`KiCad config: ${c.config_dir}`}>
      {c.kicad_running && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-900 dark:bg-amber-950/30">
          <AlertTriangle className="size-4 text-amber-500" /> KiCad is running. Changes apply after you restart it, and KiCad may overwrite the library tables if you edit them there meanwhile.
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <LibraryCard />
        <Card title={<span className="flex items-center gap-2">KiCad connection {c.connected ? <Badge tone="emerald">connected</Badge> : <Badge tone="amber">not connected</Badge>} {c.kpl_only && <Badge tone="violet">library-only</Badge>}</span>}>
          <Row ok={c.env_ok} label={`${c.env_name ?? "KPL_LIB_DIR"} path variable`}>{c.env_var ?? "not set"}</Row>
          {Object.entries(c.tables).map(([k, t]: any) => (
            <Row key={k} ok={t.missing.length === 0 && (t.kpl.length > 0 || k === "block")} label={`${{ sym: "Symbol", fp: "Footprint", block: "Design block" }[k as "sym"]} library table`}>
              {t.kpl.length || (k === "block" ? "no design blocks yet, so no" : 0)} library entries{t.missing.length ? `, missing: ${t.missing.join(", ")}` : ""} · stock libs {t.stock.length ? (t.stock.every((e: any) => e.disabled) ? "disabled" : "enabled") : "none"}
            </Row>
          ))}
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" icon={<Plug className="size-4" />} loading={connect.isPending && connect.variables === false} onClick={() => connect.mutate(false)}>Connect to KiCad</Button>
            <Button icon={<ShieldCheck className="size-4" />} loading={connect.isPending && connect.variables === true}
              onClick={() => confirm("Connect the library and DISABLE KiCad's stock symbol/footprint/block libraries? (Reversible: Disconnect or restore a backup.)") && connect.mutate(true)}>Connect · library-only mode</Button>
            <Button variant="ghost" icon={<Unplug className="size-4" />} loading={disconnect.isPending} onClick={() => confirm("Remove the library from KiCad and re-enable stock libraries?") && disconnect.mutate()}>Disconnect</Button>
          </div>
          <ErrorBox error={connect.error || disconnect.error} />
          <p className="mt-3 text-xs text-zinc-500">
            Library-only mode disables (does not delete) KiCad's built-in libraries so every new design uses curated library parts.
            A timestamped backup of the library tables and kicad_common.json is saved before every change.
          </p>
        </Card>
        <Card title="Backups">
          {c.backups.length === 0 ? <div className="text-sm text-zinc-500">No backups yet.</div> : (
            <div className="flex gap-2">
              <Select value={backup} onChange={(e) => setBackup(e.target.value)}>
                <option value="">Choose a backup…</option>{c.backups.map((b: string) => <option key={b}>{b}</option>)}
              </Select>
              <Button icon={<RotateCcw className="size-4" />} disabled={!backup} loading={restore.isPending} onClick={() => confirm(`Restore KiCad tables from ${backup}?`) && restore.mutate()}>Restore</Button>
            </div>
          )}
          <ErrorBox error={restore.error} />
          <div className="mt-6 space-y-1 text-sm">
            <div className="font-medium">Environment</div>
            <Row ok={!!data.cli} label="kicad-cli (renders previews)">{data.cli ?? "not found - set KICAD_HOME"}</Row>
            <Row ok label="KiCad config versions found">{data.versions.join(", ")}</Row>
          </div>
        </Card>
        <AppCard />
        <CategorySymbols />
        <SupplierCard />
      </div>
    </Page>
  );
}

type Check = { configured: boolean; ok: boolean; detail: string; source: string; keys: string[]; saved?: boolean; movable?: boolean };
const SUPPLIER_NAME: Record<string, string> = { lcsc: "LCSC / JLC", digikey: "DigiKey", mouser: "Mouser" };
const KEY_LABEL: Record<string, string> = { DIGIKEY_CLIENT_ID: "Client ID", DIGIKEY_CLIENT_SECRET: "Client secret", MOUSER_API_KEY: "Search API key" };

/** How to get each supplier's keys. Portals change their menus now and then; the gist stays the same. */
const SIGNUP: Record<string, React.ReactNode> = {
  digikey: (
    <ol className="list-decimal space-y-0.5 pl-4">
      <li>Sign in at <a className="underline" href="https://developer.digikey.com" target="_blank" rel="noreferrer">developer.digikey.com</a> with a DigiKey account (free).</li>
      <li>Create an <b>organization</b> (production apps live in one), then <b>Create Production App</b>. Not a sandbox app: those return dummy data.</li>
      <li>Tick the <b>Product Information v4</b> API for the app. No callback URL is needed.</li>
      <li>Copy the app's <b>Client ID</b> and <b>Client Secret</b> into the boxes here.</li>
    </ol>
  ),
  mouser: (
    <ol className="list-decimal space-y-0.5 pl-4">
      <li>Sign in to (or create) a free My Mouser account at <a className="underline" href="https://www.mouser.com" target="_blank" rel="noreferrer">mouser.com</a>.</li>
      <li>Request a <b>Search API</b> key at <a className="underline" href="https://www.mouser.com/api-search/" target="_blank" rel="noreferrer">mouser.com/api-search</a>. It arrives by email once approved.</li>
      <li>Paste the <b>Search API</b> key here. (The Order API key is a different key and won't work for part lookups.)</li>
    </ol>
  ),
};

/** Supplier APIs: actually calls each one, so a key that exists but doesn't work shows red. */
function SupplierCard() {
  const qc = useQueryClient();
  const { data, isFetching, refetch, error } = useQuery({
    queryKey: ["supplier-check"], staleTime: 5 * 60_000,
    queryFn: () => api.get<Record<string, Check>>("/api/suppliers/check"),
  });
  return (
    <Card title="Supplier APIs" actions={<Button size="sm" icon={<RotateCcw className={isFetching ? "size-3.5 animate-spin" : "size-3.5"} />} onClick={() => refetch()}>{isFetching ? "Testing…" : "Test again"}</Button>}>
      <ErrorBox error={error} />
      {!data ? <Spinner label="Testing each supplier API…" /> : (
        <div className="space-y-4">
          {Object.entries(data).map(([n, c]) => (
            <div key={n} className="flex items-start gap-2 text-sm">
              {c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-500" /> : c.configured ? <XCircle className="mt-0.5 size-4 shrink-0 text-red-500" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-500" />}
              <div className="min-w-0 flex-1">
                <div className="font-medium">{SUPPLIER_NAME[n] ?? n} <span className={c.ok ? "text-xs font-normal text-emerald-600" : c.configured ? "text-xs font-normal text-red-500" : "text-xs font-normal text-amber-600"}>{c.ok ? "working" : c.configured ? "key found, but not working" : n === "lcsc" ? "" : "not set up"}</span></div>
                <div className="text-xs text-zinc-500">{n === "lcsc" ? "No key needed." : c.detail}</div>
                {c.source && <div className="text-xs text-zinc-500">Key from: {c.source}</div>}
                {c.keys.length > 0 && <KeyForm supplier={n} c={c} onSaved={(d) => qc.setQueryData(["supplier-check"], d)} />}
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="mt-4 space-y-1 border-t border-zinc-200 pt-3 text-xs text-zinc-500 dark:border-zinc-800">
        <div className="flex items-center gap-1 font-medium text-zinc-600 dark:text-zinc-300"><ShieldCheck className="size-3.5" /> Keeping keys safe</div>
        <p>Keys you save here go into <b>Windows Credential Manager</b> (on a Mac, the Keychain): encrypted to your login, never in the app or library folder, so they can't end up in git. KiLO never shows a saved key again; to change one, paste a new one.</p>
        <p>They're <b>your</b> keys: don't put them in the library repo, a shared drive or chat. If one leaks, revoke it on the supplier's site (DigiKey: reset the app's secret; Mouser: request a new key) and paste the new one here.</p>
        <p>For scripts and CI, environment variables (<code>DIGIKEY_CLIENT_ID</code>, <code>DIGIKEY_CLIENT_SECRET</code>, <code>MOUSER_API_KEY</code>) still work and take priority over a saved key.</p>
      </div>
    </Card>
  );
}

function KeyForm({ supplier, c, onSaved }: { supplier: string; c: Check; onSaved: (d: Record<string, Check>) => void }) {
  const [open, setOpen] = useState(!c.configured);
  const [vals, setVals] = useState<Record<string, string>>({});
  const put = async (body: Record<string, string | null>) => {
    const r = await fetch("/api/suppliers/keys", { method: "PUT", headers: { "Content-Type": "application/json", "X-KiLO": "1" }, body: JSON.stringify(body) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail ?? r.statusText);
    return j as Record<string, Check>;
  };
  const save = useMutation({ mutationFn: () => put(vals), onSuccess: (d) => { setVals({}); onSaved(d); if (d[supplier]?.ok) setOpen(false); } });
  const remove = useMutation({ mutationFn: () => put(Object.fromEntries(c.keys.map((k) => [k, null]))), onSuccess: onSaved });
  const move = useMutation({
    mutationFn: async () => {
      const r = await fetch("/api/suppliers/keys/move", { method: "POST", headers: { "Content-Type": "application/json", "X-KiLO": "1" }, body: JSON.stringify({ supplier }) });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail ?? r.statusText);
      return j as { moved: string[]; not_moved: string[]; check: Record<string, Check> };
    },
    onSuccess: (d) => onSaved(d.check),
  });
  const ready = c.keys.every((k) => (vals[k] ?? "").trim());
  if (!open) return (
    <div className="mt-1 flex gap-3 text-xs">
      <button className="text-emerald-600 hover:underline" onClick={() => setOpen(true)}>{c.configured ? "change key" : "set up"}</button>
      {c.movable && <button className="font-medium text-emerald-600 hover:underline" disabled={move.isPending}
        title="Copies the key into Windows Credential Manager, checks it, then deletes the Windows environment variable"
        onClick={() => confirm(`Move the ${SUPPLIER_NAME[supplier]} key from your Windows environment variables into Windows Credential Manager? `
          + "The variable is deleted afterwards, so other programs that use it would need it set again.") && move.mutate()}>
        {move.isPending ? "moving…" : "move to KiLO (Credential Manager)"}</button>}
      {c.saved && <button className="text-zinc-500 hover:text-red-500 hover:underline" disabled={remove.isPending}
        onClick={() => confirm(`Remove the saved ${SUPPLIER_NAME[supplier]} key from this computer?`) && remove.mutate()}>remove saved key</button>}
      {(move.error || remove.error) && <span className="text-red-500">{String((move.error ?? remove.error as Error)?.message ?? "")}</span>}
    </div>
  );
  return (
    <div className="mt-2 space-y-2 rounded-lg bg-zinc-50 p-3 text-xs dark:bg-zinc-900">
      <div className="text-zinc-600 dark:text-zinc-400">{SIGNUP[supplier]}</div>
      {/environment/.test(c.source) && (
        <div className="rounded bg-amber-50 px-2 py-1 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
          The key comes from an environment variable, which takes priority over one saved here.
          {c.movable ? " Use Move to KiLO instead to switch it over." : " Remove that variable (then restart KiLO) to use the saved key."}
        </div>
      )}
      <form className="space-y-1.5" onSubmit={(e) => { e.preventDefault(); if (ready) save.mutate(); }}>
        {c.keys.map((k) => (
          <label key={k} className="flex items-center gap-2">
            <span className="w-28 shrink-0 text-zinc-500">{KEY_LABEL[k] ?? k}</span>
            <input type="password" autoComplete="off" spellCheck={false} value={vals[k] ?? ""} placeholder={c.configured ? "(unchanged)" : ""}
              onChange={(e) => setVals({ ...vals, [k]: e.target.value })}
              className="h-7 min-w-0 flex-1 rounded border border-zinc-300 bg-white px-2 font-mono dark:border-zinc-700 dark:bg-zinc-950" />
          </label>
        ))}
        <div className="flex items-center gap-2 pt-1">
          <Button size="sm" variant="primary" type="submit" disabled={!ready} loading={save.isPending}>Save & test</Button>
          {c.configured && <button type="button" className="text-zinc-500 hover:underline" onClick={() => setOpen(false)}>cancel</button>}
        </div>
      </form>
      <ErrorBox error={save.error ?? remove.error} />
    </div>
  );
}

function CategorySymbols() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["catsyms"], queryFn: () => api.get<{ prefix: string; name: string; symbol: string }[]>("/api/settings/category-symbols") });
  const [edit, setEdit] = useState<string | null>(null);
  const set = useMutation({
    mutationFn: ({ prefix, symbol }: { prefix: string; symbol: string }) => api.put(`/api/settings/category-symbols/${prefix}`, { symbol }),
    onSuccess: () => { setEdit(null); qc.invalidateQueries({ queryKey: ["catsyms"] }); qc.invalidateQueries({ queryKey: ["git"] }); },
  });
  return (
    <Card title="Default KiCad symbol per category" className="lg:row-span-2">
      <p className="mb-3 text-xs text-zinc-500">
        New parts in a category start from this KiCad symbol: imports, the passive generator, and the suggestions in the symbol browser.
        Categories without a default (ICs, connectors…) use the KiCad symbol named for the MPN when one exists.
        Stored in the library repo's <code>kpl.yaml</code>.
      </p>
      <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
        {data?.map((c) => (
          <div key={c.prefix} className="flex items-center gap-3 py-1.5 text-sm">
            <span className="w-12 font-mono text-xs text-zinc-500">{c.prefix}</span>
            <span className="w-40 truncate">{c.name}</span>
            {c.symbol ? (
              <span className="flex min-w-0 flex-1 items-center gap-2">
                <SvgView url={urls.stockSymbolSvg(c.symbol.split(":")[0], c.symbol.split(":")[1])} className="h-8 w-14 !p-0" />
                <span className="truncate font-mono text-xs">{c.symbol}</span>
              </span>
            ) : <span className="flex-1 text-xs text-zinc-400">none</span>}
            <Button size="sm" variant="ghost" icon={<Library className="size-3.5" />} onClick={() => setEdit(c.prefix)}>Choose</Button>
            {c.symbol && <button title="Clear" onClick={() => set.mutate({ prefix: c.prefix, symbol: "" })} className="rounded p-1 text-zinc-400 hover:text-red-500"><X className="size-3.5" /></button>}
          </div>
        ))}
      </div>
      <ErrorBox error={set.error} />
      {edit && <KicadBrowser kind="symbol" title={`Default KiCad symbol for ${edit}`} pickLabel={`Make default for ${edit}`}
        initialQuery={""} busy={set.isPending} onClose={() => setEdit(null)} onPick={(it) => set.mutate({ prefix: edit, symbol: it.ref })} />}
    </Card>
  );
}

function AppCard() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["appinfo"], queryFn: () => api.get<any>("/api/app") });
  const [stopped, setStopped] = useState(false);
  const auto = useMutation({
    mutationFn: (on: boolean) => fetch("/api/app/autostart", { method: "PUT", headers: { "Content-Type": "application/json", "X-KiLO": "1" }, body: JSON.stringify({ on }) })
      .then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); return r.json(); }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["appinfo"] }),
  });
  const quit = useMutation({
    mutationFn: () => fetch("/api/app/quit", { method: "POST", headers: { "X-KiLO": "1" } }).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); }),
    onSuccess: () => setStopped(true),
  });
  if (!data) return null;
  if (stopped) return (
    <Card title="KiLO app"><div className="text-sm">KiLO has stopped. Start it again from the Desktop / Start-menu shortcut (or <code>kilo.cmd</code>).</div></Card>
  );
  return (
    <Card title="KiLO app">
      <div className="space-y-3 text-sm">
        <div>
          {data.window ? <>Running in <b>its own window</b>. Closing the window keeps KiLO running in the <b>system tray</b>: click the green <b>K</b> icon (it may be under the <b>^</b> overflow arrow) to bring it back, or right-click it to quit.</>
            : data.mode === "tray" ? <>Running in the <b>system tray</b>: look for the green <b>K</b> icon (it may be under the <b>^</b> overflow arrow). Click it to open KiLO; right-click for more.</>
            : <>Running in a <b>console window</b>. Closing that window stops KiLO. The Desktop shortcut starts it in the system tray instead.</>}
        </div>
        {data.windows && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={data.autostart} disabled={auto.isPending} onChange={(e) => auto.mutate(e.target.checked)} />
            Start KiLO in the tray when I sign in to Windows
          </label>
        )}
        <div className="flex items-center gap-2">
          <Button variant="danger" size="sm" icon={<Power className="size-3.5" />} disabled={!data.can_quit} loading={quit.isPending}
            onClick={() => confirm("Stop the KiLO server? This page will stop working until you start KiLO again.") && quit.mutate()}>Quit KiLO</Button>
          <span className="truncate text-xs text-zinc-500" title={data.log}>Log: {data.log}</span>
        </div>
        <ErrorBox error={auto.error || quit.error} />
        <UpdateRow />
      </div>
    </Card>
  );
}

type UpdateState = { version: string; commit: string; branch: string; behind: number; dirty: boolean; changes: string[];
  can_update: boolean; problem: string | null; can_relaunch: boolean };

/** Version, and a one-click update when the app's GitHub repo has newer commits. */
export function UpdateRow() {
  const qc = useQueryClient();
  const { data: u, isFetching } = useQuery({ queryKey: ["app-update"], queryFn: () => api.get<UpdateState>("/api/app/update"), staleTime: 3600_000 });
  const [done, setDone] = useState<null | { to: string; relaunching: boolean; packages_changed: boolean }>(null);
  const check = useMutation({ mutationFn: () => api.get<UpdateState>("/api/app/update?refresh=true"), onSuccess: (d) => qc.setQueryData(["app-update"], d) });
  const go = useMutation({
    mutationFn: () => fetch("/api/app/update", { method: "POST", headers: { "X-KiLO": "1" } }).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail); return r.json(); }),
    onSuccess: (r) => { setDone(r); if (r.relaunching) setTimeout(() => waitAndReload(), 3000); },
  });
  if (!u) return null;
  return (
    <div className="border-t border-zinc-100 pt-3 dark:border-zinc-800">
      <div className="flex flex-wrap items-center gap-2">
        <span>KiLO <b>{u.version}</b> <span className="font-mono text-xs text-zinc-500">{u.commit}</span></span>
        {u.behind > 0 ? <Badge tone="emerald">update available: {u.behind} change{u.behind > 1 ? "s" : ""}</Badge>
          : !u.problem && <span className="text-xs text-zinc-500">up to date</span>}
        <button className="text-xs text-emerald-600 hover:underline" disabled={check.isPending || isFetching} onClick={() => check.mutate()}>
          {check.isPending ? "checking…" : "Check for updates"}</button>
      </div>
      {u.problem && <div className="mt-1 text-xs text-amber-600">{u.problem}</div>}
      {u.behind > 0 && (
        <div className="mt-2">
          <ul className="mb-2 list-disc pl-5 text-xs text-zinc-500">{u.changes.slice(0, 8).map((c, i) => <li key={i}>{c}</li>)}</ul>
          {done ? <div className="text-sm">Updated to {done.to}. {done.relaunching ? "Restarting KiLO…" : "Restart KiLO to use it (kilo.sh / kilo.cmd --console)."}
              {done.packages_changed && " New packages install as it starts, so this can take a minute."}</div>
            : <Button size="sm" variant="primary" disabled={!u.can_update} loading={go.isPending}
                onClick={() => confirm(u.can_relaunch ? "Update KiLO and restart it now?" : "Update KiLO? You'll restart it yourself afterwards.") && go.mutate()}>
                {u.can_relaunch ? "Update and restart" : "Update"}</Button>}
        </div>
      )}
      <ErrorBox error={check.error || go.error} />
    </div>
  );
}

/** After a self-restart: poll until the server answers again, then reload onto the new version. */
function waitAndReload(tries = 60) {
  fetch("/api/app").then((r) => (r.ok ? window.location.reload() : Promise.reject())).catch(() => tries > 0 && setTimeout(() => waitAndReload(tries - 1), 1000));
}

function LibraryCard() {
  const { data } = useLibrary();
  const [open, setOpen] = useState(false);
  if (!data) return null;
  const l = data.current;
  return (
    <Card title={<span className="flex items-center gap-2">Library {l.git && <GitBranch className="size-3.5 text-zinc-400" />}</span>} className="lg:col-span-2"
      actions={<Button size="sm" variant="primary" icon={<ArrowRightLeft className="size-3.5" />} onClick={() => setOpen(true)}>Switch library…</Button>}>
      <div className="text-sm font-medium">{l.name ?? "Library"} <span className="font-normal text-zinc-500">· {l.parts} parts · {l.symbol_libs} symbol libs · {l.footprints} footprints</span></div>
      <div className="font-mono text-xs text-zinc-500">{l.path}</div>
      {data.locked_by && <div className="mt-2 text-xs text-amber-600">Pinned by the <code>{data.locked_by}</code> environment variable.</div>}
      {!!data.recent.length && <div className="mt-2 text-xs text-zinc-500">Also used here: {data.recent.map((r) => r.path.split(/[\\/]/).pop()).join(", ")}</div>}
      {open && <LibraryDialog onClose={() => setOpen(false)} />}
    </Card>
  );
}
