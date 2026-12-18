import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Search, Box, Footprints, FileText, ShoppingCart, PenTool, PlusCircle, Library, X, Wand2, GitMerge } from "lucide-react";
import { api, Part, Summary } from "../api";
import { Page } from "../App";
import { Badge, Button, Empty, ErrorBox, Input, Select, Spinner, cx } from "../components/ui";
import { BrowserItem, KicadBrowser } from "../components/KicadBrowser";

const AREAS = [
  { k: "symbol", icon: PenTool, label: "Symbol" },
  { k: "footprint", icon: Footprints, label: "Footprint" },
  { k: "3d", icon: Box, label: "3D model" },
  { k: "data", icon: FileText, label: "Data (MPN, datasheet…)" },
  { k: "supplier", icon: ShoppingCart, label: "Suppliers" },
];

export function AreaBadges({ p }: { p: Part }) {
  return (
    <div className="flex gap-1">
      {AREAS.map((a) => {
        const s = p.missing[a.k];
        const issues = p.issues.filter((i) => i.area === a.k).map((i) => i.message).join("\n");
        return (
          <span key={a.k} title={`${a.label}${issues ? ":\n" + issues : ": OK"}`}
            className={cx("grid size-6 place-items-center rounded",
              s === "error" ? "bg-red-100 text-red-600 dark:bg-red-950 dark:text-red-400"
                : s === "warn" ? "bg-amber-100 text-amber-600 dark:bg-amber-950 dark:text-amber-400"
                  : "bg-emerald-50 text-emerald-600 dark:bg-emerald-950/40 dark:text-emerald-500")}>
            <a.icon className="size-3.5" />
          </span>
        );
      })}
    </div>
  );
}

export default function PartsPage() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const { data: parts, isLoading } = useQuery({ queryKey: ["parts"], queryFn: () => api.get<Part[]>("/api/parts") });
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const [q, setQ] = useState(sp.get("q") ?? "");
  const cat = sp.get("cat") ?? "";
  const missing = sp.get("missing") ?? "";
  const health = sp.get("health") ?? "";
  const set = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    v ? n.set(k, v) : n.delete(k);
    setSp(n, { replace: true });
  };

  const rows = useMemo(() => {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    return (parts ?? []).filter((p) => {
      if (cat && p.category !== cat) return false;
      if (health === "errors" && !p.issues.some((i) => i.severity === "error")) return false;
      if (health === "warnings" && !p.issues.some((i) => i.severity !== "info")) return false;
      if (health === "clean" && p.issues.some((i) => i.severity !== "info")) return false;
      if (missing) {
        const m: Record<string, (p: Part) => boolean> = {
          footprint: (p) => p.issues.some((i) => ["no_footprint", "footprint_missing", "footprint_external"].includes(i.code)),
          "3d": (p) => p.issues.some((i) => i.area === "3d" && i.severity === "error"),
          datasheet: (p) => p.issues.some((i) => i.code === "missing_datasheet"),
          mpn: (p) => p.issues.some((i) => i.code === "missing_mpn"),
          supplier: (p) => p.issues.some((i) => i.code === "no_supplier"),
        };
        if (m[missing] && !m[missing](p)) return false;
      }
      if (!terms.length) return true;
      const hay = [p.ipn, ...Object.values(p.fields), p.footprint_ref].join(" ").toLowerCase();
      return terms.every((t) => hay.includes(t));
    });
  }, [parts, q, cat, missing, health]);

  // publish the visible order for prev/next navigation on the part page
  useEffect(() => {
    sessionStorage.setItem("kpl-nav", JSON.stringify({ ids: rows.map((r) => r.ipn), search: sp.toString() }));
  }, [rows, sp]);

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const toggle = (ipn: string) => setSelected((s) => { const n = new Set(s); n.has(ipn) ? n.delete(ipn) : n.add(ipn); return n; });
  const allShown = rows.length > 0 && rows.every((r) => selected.has(r.ipn));

  return (
    <Page title="Parts" subtitle={parts ? `${rows.length} of ${parts.length} parts` : undefined}
      actions={<Link to="/new"><span className="inline-flex h-9 items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 text-sm font-medium text-white hover:bg-emerald-500"><PlusCircle className="size-4" />New part</span></Link>}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-80">
          <Search className="absolute left-2.5 top-2.5 size-4 text-zinc-400" />
          <Input autoFocus value={q} onChange={(e) => { setQ(e.target.value); set("q", e.target.value); }} placeholder="Search IPN, MPN, value, manufacturer, LCSC…" className="pl-8" />
        </div>
        <Select value={cat} onChange={(e) => set("cat", e.target.value)}>
          <option value="">All categories</option>
          {s?.categories.map((c) => <option key={c.prefix} value={c.prefix}>{c.prefix} - {c.name} ({c.count})</option>)}
        </Select>
        <Select value={health} onChange={(e) => set("health", e.target.value)}>
          <option value="">Any health</option>
          <option value="errors">Has errors</option>
          <option value="warnings">Errors or warnings</option>
          <option value="clean">Clean</option>
        </Select>
        <Select value={missing} onChange={(e) => set("missing", e.target.value)}>
          <option value="">Missing…</option>
          <option value="footprint">Missing footprint</option>
          <option value="3d">Missing 3D model</option>
          <option value="datasheet">Missing datasheet</option>
          <option value="mpn">Missing MPN</option>
          <option value="supplier">Missing supplier PN</option>
        </Select>
      </div>
      {selected.size > 0 && <BulkBar ipns={[...selected]} parts={parts ?? []} onClear={() => setSelected(new Set())} />}
      {isLoading ? <Spinner /> : !rows.length ? (
        <Empty icon={<Search className="size-8" />} title={parts?.length ? "No parts match" : "Your library is empty"}>
          {parts?.length ? "Try clearing filters." : <>Start with the <Link className="text-emerald-600 underline" to="/import">Import Inbox</Link> or add a <Link className="text-emerald-600 underline" to="/new">new part</Link>.</>}
        </Empty>
      ) : (
        <div className="overflow-hidden rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          <table className="w-full text-sm">
            <thead className="bg-zinc-50 text-left text-xs uppercase tracking-wide text-zinc-500 dark:bg-zinc-900">
              <tr className="border-b border-zinc-200 dark:border-zinc-800">
                <th className="w-8 px-3 py-2"><input type="checkbox" checked={allShown} title="Select all shown"
                  onChange={() => setSelected(allShown ? new Set() : new Set(rows.map((r) => r.ipn)))} /></th>
                <th className="px-3 py-2">IPN</th>
                <th className="px-3 py-2">Value</th>
                <th className="px-3 py-2">MPN</th>
                <th className="px-3 py-2">Manufacturer</th>
                <th className="px-3 py-2">Package</th>
                <th className="px-3 py-2">LCSC</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Score</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.ipn} onClick={() => nav(`/parts/${p.ipn}`)}
                  className="cursor-pointer border-b border-zinc-100 last:border-0 hover:bg-emerald-50/50 dark:border-zinc-800/60 dark:hover:bg-zinc-800/50">
                  <td className="px-3 py-1.5" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={selected.has(p.ipn)} onChange={() => toggle(p.ipn)} />
                  </td>
                  <td className="px-3 py-1.5 font-mono text-xs font-medium">{p.ipn}</td>
                  <td className="px-3 py-1.5">{p.fields.Value}</td>
                  <td className="max-w-56 truncate px-3 py-1.5" title={p.fields.Description}>{p.fields.MPN || <span className="text-red-500">—</span>}</td>
                  <td className="max-w-40 truncate px-3 py-1.5 text-zinc-500">{p.fields.Manufacturer}</td>
                  <td className="max-w-40 truncate px-3 py-1.5 text-zinc-500">{p.fields.Package}</td>
                  <td className="px-3 py-1.5">
                    {p.fields.LCSC ? <span className="font-mono text-xs">{p.fields.LCSC}</span> : <span className="text-zinc-400">—</span>}
                    {p.fields.JLC_Type === "Basic" && <Badge tone="emerald" className="ml-1">Basic</Badge>}
                  </td>
                  <td className="px-3 py-1.5"><AreaBadges p={p} /></td>
                  <td className="px-3 py-1.5 text-right">
                    <Badge tone={p.score >= 90 ? "emerald" : p.score >= 70 ? "amber" : "red"}>{p.score}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Page>
  );
}

type BulkResult = { ipn: string; status: string; check: { missing_pads: string[]; unconnected_pads: string[] } | null; error?: string };

function BulkBar({ ipns, parts, onClear }: { ipns: string[]; parts: Part[]; onClear: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [plan, setPlan] = useState<{ item: BrowserItem; results: BulkResult[] } | null>(null);
  const cats = [...new Set(parts.filter((p) => ipns.includes(p.ipn)).map((p) => p.category))];
  const defaults = useQuery({ queryKey: ["catsyms"], queryFn: () => api.get<{ prefix: string; symbol: string }[]>("/api/settings/category-symbols") });
  const sugg: BrowserItem[] = (defaults.data ?? []).filter((d) => d.symbol && cats.includes(d.prefix))
    .map((d) => ({ lib: d.symbol.split(":")[0], name: d.symbol.split(":")[1], ref: d.symbol, why: `${d.prefix} default` }));
  const dry = useMutation({
    mutationFn: (it: BrowserItem) => api.post<{ results: BulkResult[] }>("/api/parts/bulk-symbol", { ipns, lib: it.lib, name: it.name, dry_run: true }),
    onSuccess: (r, it) => { setOpen(false); setPlan({ item: it, results: r.results }); },
  });
  const apply = useMutation({
    mutationFn: (force: boolean) => api.post<{ results: BulkResult[] }>("/api/parts/bulk-symbol", { ipns, lib: plan!.item.lib, name: plan!.item.name, force }),
    onSuccess: (r) => {
      ["parts", "summary", "git"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      ipns.forEach((i) => qc.invalidateQueries({ queryKey: ["part", i] }));
      setPlan({ ...plan!, results: r.results });
    },
  });
  const ok = plan?.results.filter((r) => r.status === "ok").length ?? 0;
  const bad = plan?.results.filter((r) => r.status !== "ok" && r.status !== "applied") ?? [];
  const applied = plan?.results.filter((r) => r.status === "applied").length ?? 0;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm dark:border-emerald-900 dark:bg-emerald-950/30">
      <b>{ipns.length} selected</b>
      <Button size="sm" variant="primary" icon={<Library className="size-3.5" />} onClick={() => setOpen(true)}>Assign KiCad symbol…</Button>
      {cats.some((c) => c === "RES" || c === "CAP") && <BulkDisti ipns={parts.filter((p) => ipns.includes(p.ipn) && (p.category === "RES" || p.category === "CAP")).map((p) => p.ipn)} />}
      {cats.some((c) => c === "RES" || c === "CAP") && <BulkPick ipns={parts.filter((p) => ipns.includes(p.ipn) && (p.category === "RES" || p.category === "CAP")).map((p) => p.ipn)} />}
      {ipns.length >= 2 && (
        <Button size="sm" icon={<GitMerge className="size-3.5" />}
          onClick={() => nav(`/duplicates?ipns=${[...ipns].sort().map(encodeURIComponent).join(",")}`)}>Merge {ipns.length} parts…</Button>
      )}
      <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} onClick={onClear}>Clear</Button>
      {plan && (
        <div className="w-full space-y-1.5 border-t border-emerald-200 pt-2 dark:border-emerald-900">
          <div><span className="font-mono">{plan.item.ref}</span>: {applied ? <b className="text-emerald-700">{applied} updated.</b> : <>{ok} fit exactly{bad.length ? `, ${bad.length} don't fit their footprint` : ""}.</>}</div>
          {bad.length > 0 && (
            <ul className="max-h-32 overflow-auto text-xs text-amber-700 dark:text-amber-400">
              {bad.map((b) => <li key={b.ipn}><span className="font-mono">{b.ipn}</span>: {b.error ?? (b.check?.missing_pads.length ? `pins without pad ${b.check.missing_pads.join(",")}` : `pads without pin ${b.check?.unconnected_pads.join(",")}`)}</li>)}
            </ul>
          )}
          {!applied && (
            <div className="flex gap-2">
              <Button size="sm" variant="primary" disabled={!ok} loading={apply.isPending && apply.variables === false} onClick={() => apply.mutate(false)}>Apply to the {ok} that fit</Button>
              {bad.length > 0 && <Button size="sm" variant="danger" loading={apply.isPending && apply.variables === true} onClick={() => confirm("Apply to every selected part, even where pins and pads don't line up?") && apply.mutate(true)}>Apply to all {plan.results.length}</Button>}
              <Button size="sm" variant="ghost" onClick={() => setPlan(null)}>Cancel</Button>
            </div>
          )}
          <ErrorBox error={apply.error} />
        </div>
      )}
      {open && <KicadBrowser kind="symbol" title={`KiCad symbol for ${ipns.length} part(s)`} pickLabel="Check & assign"
        suggestions={sugg.length ? sugg : undefined} busy={dry.isPending} error={dry.error}
        onClose={() => setOpen(false)} onPick={(it) => dry.mutate(it)} />}
    </div>
  );
}

type PickRes = { ipn: string; status: string; reason?: string; value?: string; choice?: { lcsc: string; mpn: string; jlc_type: string; stock: number | null };
  duplicate_of?: string; applied?: boolean; merged_into?: string };

/** Pick real LCSC parts for the selected R/C (JLC Basic, else the most stock); dry run first. */
function BulkPick({ ipns }: { ipns: string[] }) {
  const qc = useQueryClient();
  const [res, setRes] = useState<PickRes[] | null>(null);
  const run = useMutation({
    mutationFn: (o: { apply: boolean; merge?: boolean }) => api.post<{ results: PickRes[] }>("/api/parts/autopick", { ipns, apply: o.apply, merge_duplicates: o.merge }),
    onSuccess: (r, o) => {
      setRes(r.results);
      if (o.apply) ["parts", "summary", "git", "part"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    },
  });
  const done = res?.some((r) => r.applied || r.merged_into);
  const ok = res?.filter((r) => r.status === "ok").length ?? 0;
  const dup = res?.filter((r) => r.status === "duplicate").length ?? 0;
  return (
    <>
      <Button size="sm" icon={<Wand2 className="size-3.5" />} loading={run.isPending && !run.variables?.apply} onClick={() => run.mutate({ apply: false })}>
        Auto-pick LCSC ({ipns.length} R/C)…
      </Button>
      {res && (
        <div className="w-full space-y-1.5 border-t border-emerald-200 pt-2 dark:border-emerald-900">
          <table className="w-full text-xs">
            <tbody>
              {res.map((r) => (
                <tr key={r.ipn} className="border-t border-emerald-100 dark:border-emerald-950">
                  <td className="py-0.5 pr-2 font-mono">{r.ipn}</td><td className="pr-2">{r.value}</td>
                  <td className="pr-2 font-mono">{r.choice ? `${r.choice.lcsc} ${r.choice.mpn}` : ""}</td>
                  <td className={r.status === "ok" ? "text-emerald-700 dark:text-emerald-400" : r.status === "duplicate" ? "text-amber-700 dark:text-amber-400" : "text-zinc-500"}>
                    {r.applied ? "updated" : r.merged_into ? `merged into ${r.merged_into}` : r.reason}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!done && (
            <div className="flex gap-2">
              <Button size="sm" variant="primary" disabled={!ok} loading={run.isPending && run.variables?.apply && !run.variables?.merge} onClick={() => run.mutate({ apply: true })}>Fill {ok} part(s)</Button>
              {dup > 0 && <Button size="sm" loading={run.isPending && !!run.variables?.merge} onClick={() => confirm(`Also delete ${dup} duplicate part(s) and use the existing identical part instead?`) && run.mutate({ apply: true, merge: true })}>Fill + merge {dup} duplicate(s)</Button>}
              <Button size="sm" variant="ghost" onClick={() => setRes(null)}>Cancel</Button>
            </div>
          )}
          <ErrorBox error={run.error} />
        </div>
      )}
    </>
  );
}

type DRes = { ipn: string; status: string; reason?: string; value?: string; applied?: boolean; fields: Record<string, string>;
  providers: Record<string, { choice?: { pn: string; mpn: string; stock: number }; reason?: string; error?: string }> };

/** DigiKey / Mouser numbers for the selected R/C: in-spec part with the most stock; dry run first. */
function BulkDisti({ ipns }: { ipns: string[] }) {
  const qc = useQueryClient();
  const [res, setRes] = useState<DRes[] | null>(null);
  const [force, setForce] = useState(false);
  const run = useMutation({
    mutationFn: (apply: boolean) => api.post<{ results: DRes[] }>("/api/parts/distipick", { ipns, apply, force }),
    onSuccess: (r, apply) => { setRes(r.results); if (apply) ["parts", "summary", "git", "part"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); },
  });
  const n = res?.filter((r) => Object.keys(r.fields).length).length ?? 0;
  const done = res?.some((r) => r.applied);
  return (
    <>
      <Button size="sm" icon={<Wand2 className="size-3.5" />} loading={run.isPending && run.variables === false} onClick={() => run.mutate(false)}>DigiKey/Mouser pick…</Button>
      {res && (
        <div className="w-full space-y-1.5 border-t border-emerald-200 pt-2 dark:border-emerald-900">
          <table className="w-full text-xs">
            <tbody>
              {res.map((r) => (
                <tr key={r.ipn} className="border-t border-emerald-100 align-top dark:border-emerald-950">
                  <td className="py-0.5 pr-2 font-mono">{r.ipn}</td><td className="pr-2">{r.value}</td>
                  {["digikey", "mouser"].map((pv) => {
                    const d = r.providers?.[pv];
                    return <td key={pv} className="pr-2">{d?.choice ? <span className="font-mono">{d.choice.pn} <span className="text-zinc-500">({d.choice.stock.toLocaleString()})</span></span>
                      : <span className={d?.error ? "text-red-600" : "text-zinc-500"}>{d?.error ?? d?.reason ?? r.reason}</span>}</td>;
                  })}
                  <td>{r.applied && <span className="text-emerald-700">updated</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!done && (
            <div className="flex items-center gap-2">
              <Button size="sm" variant="primary" disabled={!n} loading={run.isPending && run.variables === true} onClick={() => run.mutate(true)}>Fill {n} part(s)</Button>
              <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> re-pick existing numbers</label>
              <Button size="sm" variant="ghost" onClick={() => setRes(null)}>Cancel</Button>
            </div>
          )}
          <ErrorBox error={run.error} />
        </div>
      )}
    </>
  );
}
