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
          <Row ok={c.env_ok} label="KPL_LIB_DIR path variable">{c.env_var ?? "not set"}</Row>
          {Object.entries(c.tables).map(([k, t]: any) => (
            <Row key={k} ok={t.missing.length === 0 && t.kpl.length > 0} label={`${{ sym: "Symbol", fp: "Footprint", block: "Design block" }[k as "sym"]} library table`}>
              {t.kpl.length} library entries{t.missing.length ? `, missing: ${t.missing.join(", ")}` : ""} · stock libs {t.stock.length ? (t.stock.every((e: any) => e.disabled) ? "disabled" : "enabled") : "none"}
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

type Check = { configured: boolean; ok: boolean; detail: string; source: string; keys: string[] };
const SUPPLIER_NAME: Record<string, string> = { lcsc: "LCSC / JLC", digikey: "DigiKey", mouser: "Mouser" };

/** Supplier APIs: actually calls each one, so a key that exists but doesn't work shows red. */
function SupplierCard() {
  const { data, isFetching, refetch, error } = useQuery({
    queryKey: ["supplier-check"], staleTime: 5 * 60_000,
    queryFn: () => api.get<Record<string, Check>>("/api/suppliers/check"),
  });
  return (
    <Card title="Supplier APIs" actions={<Button size="sm" icon={<RotateCcw className={isFetching ? "size-3.5 animate-spin" : "size-3.5"} />} onClick={() => refetch()}>{isFetching ? "Testing…" : "Test again"}</Button>}>
      <ErrorBox error={error} />
      {!data ? <Spinner label="Testing each supplier API…" /> : (
        <div className="space-y-3">
          {Object.entries(data).map(([n, c]) => (
            <div key={n} className="flex items-start gap-2 text-sm">
              {c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-500" /> : c.configured ? <XCircle className="mt-0.5 size-4 shrink-0 text-red-500" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-500" />}
              <div className="min-w-0">
                <div className="font-medium">{SUPPLIER_NAME[n] ?? n} <span className={c.ok ? "text-xs font-normal text-emerald-600" : c.configured ? "text-xs font-normal text-red-500" : "text-xs font-normal text-amber-600"}>{c.ok ? "working" : c.configured ? "key found, but not working" : "not set up"}</span></div>
                <div className="text-xs text-zinc-500">{c.detail}</div>
                {c.source && <div className="text-xs text-zinc-500">{c.keys.join(", ")} read from: {c.source}</div>}
              </div>
            </div>
          ))}
        </div>
      )}
      <p className="mt-3 text-xs text-zinc-500">Credentials stay on this machine. They're read from the process environment, a gitignored <code>.env</code> in the repo root, or your Windows user environment, in that order. After changing a Windows environment variable, restart KiLO from the tray.</p>
    </Card>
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
      </div>
    </Card>
  );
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
