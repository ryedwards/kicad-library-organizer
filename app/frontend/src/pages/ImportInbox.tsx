import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { RefreshCw, Check, X, ChevronDown, ChevronRight, Inbox, CheckCheck } from "lucide-react";
import { useEffect } from "react";
import { api, Summary } from "../api";
import { Page } from "../App";
import { Badge, Button, Empty, ErrorBox, Input, Select, Spinner, Tabs, cx } from "../components/ui";

type Cand = {
  id: string; key_kind: string; key: string; lib_id: string; value: string; footprint: string; fields: Record<string, string>;
  refs: Record<string, string[]>; count: number; category: string; package: string | null; status: string; title: string;
  has_symbol: boolean; has_footprint: boolean; footprint_source: string; existing_ipn: string | null; accepted_ipn?: string; lib_ids: string[];
};

export default function ImportInbox() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<"new" | "accepted" | "in_library" | "rejected" | "all">("new");
  const [root, setRoot] = useState("");
  const [q, setQ] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["inbox"], queryFn: () => api.get<Cand[]>("/api/import/inbox") });
  const scan = useMutation({ mutationFn: () => api.post<any>("/api/import/scan", root ? { root } : {}), onSuccess: () => qc.invalidateQueries({ queryKey: ["inbox"] }) });
  const rows = useMemo(() => (data ?? []).filter((c) => (status === "all" || c.status === status) &&
    (!q || [c.title, c.lib_id, c.value, c.footprint, ...Object.values(c.fields)].join(" ").toLowerCase().includes(q.toLowerCase()))), [data, status, q]);
  const counts = (s: string) => (data ?? []).filter((c) => c.status === s).length;
  return (
    <Page title="Import Inbox" subtitle="Parts harvested from your existing KiCad designs, grouped by MPN → LCSC → value+footprint. Accept to turn them into atomic library parts."
      actions={<>
        <Input placeholder="Projects root (default: parent of this repo)" value={root} onChange={(e) => setRoot(e.target.value)} className="w-72" />
        <Button icon={<RefreshCw className="size-4" />} loading={scan.isPending} onClick={() => scan.mutate()}>Scan designs</Button>
        <AcceptAll count={counts("new")} />
      </>}>
      <ErrorBox error={scan.error} />
      {scan.data && <div className="mb-3 text-sm text-zinc-500">Scanned {scan.data.projects.length} projects ({scan.data.projects.join(", ")}) → {scan.data.candidates} candidates</div>}
      <div className="mb-3 flex items-center gap-3">
        <Tabs value={status} onChange={setStatus} tabs={[
          { id: "new", label: `To review (${counts("new")})` }, { id: "accepted", label: `Accepted (${counts("accepted")})` },
          { id: "in_library", label: `Already in the library (${counts("in_library")})` }, { id: "rejected", label: `Rejected (${counts("rejected")})` }, { id: "all", label: "All" }]} />
        <Input placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} className="w-64" />
      </div>
      {isLoading ? <Spinner /> : !data?.length ? (
        <Empty icon={<Inbox className="size-8" />} title="Inbox is empty">Click <b>Scan designs</b> to harvest every part used in the KiCad projects next to this repo.</Empty>
      ) : (
        <div className="overflow-hidden rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          {rows.map((c) => <Row key={c.id} c={c} />)}
          {!rows.length && <div className="p-6 text-center text-sm text-zinc-500">Nothing here.</div>}
        </div>
      )}
    </Page>
  );
}

function Row({ c }: { c: Cand }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const opts = useQuery({ queryKey: ["inboxopt", c.id], enabled: open && c.status === "new", queryFn: () => api.get<any>(`/api/import/inbox/${c.id}`) });
  const [cat, setCat] = useState(c.category);
  const done = () => { ["inbox", "parts", "summary", "git"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); };
  const accept = useMutation({ mutationFn: (o: any) => api.post<{ ipn: string }>(`/api/import/inbox/${c.id}/accept`, { ...o, category: cat }), onSuccess: done });
  const reject = useMutation({ mutationFn: () => api.post(`/api/import/inbox/${c.id}/reject`), onSuccess: done });
  const projects = Object.entries(c.refs);
  return (
    <div className="border-b border-zinc-100 last:border-0 dark:border-zinc-800">
      <div className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-zinc-50 dark:hover:bg-zinc-800/40" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown className="size-4 text-zinc-400" /> : <ChevronRight className="size-4 text-zinc-400" />}
        <span className="w-10 text-right font-semibold tabular-nums">{c.count}×</span>
        <Badge tone="violet" className="w-12 justify-center">{c.category}</Badge>
        <div className="min-w-0 flex-1">
          <div className="truncate font-medium">{c.title}</div>
          <div className="truncate text-xs text-zinc-500">{c.lib_id} · {c.footprint || "no footprint"}</div>
        </div>
        <div className="hidden w-40 truncate text-xs text-zinc-500 md:block">{projects.map(([p]) => p).join(", ")}</div>
        <div className="flex w-56 flex-wrap justify-end gap-1">
          <Badge tone={c.key_kind === "mpn" ? "emerald" : c.key_kind === "lcsc" ? "sky" : "amber"}>{c.key_kind === "generic" ? "no MPN" : c.key_kind.toUpperCase()}</Badge>
          {c.fields.LCSC && <Badge tone="sky">{c.fields.LCSC}</Badge>}
          {!c.has_footprint && <Badge tone="red">no footprint</Badge>}
          {c.existing_ipn && <Link to={`/parts/${c.existing_ipn}`} onClick={(e) => e.stopPropagation()}><Badge tone="emerald">{c.existing_ipn}</Badge></Link>}
          {c.accepted_ipn && <Link to={`/parts/${c.accepted_ipn}`} onClick={(e) => e.stopPropagation()}><Badge tone="emerald">{c.accepted_ipn}</Badge></Link>}
        </div>
      </div>
      {open && (
        <div className="space-y-3 bg-zinc-50/70 px-12 py-3 text-sm dark:bg-zinc-950/40">
          <div className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
            {Object.entries(c.fields).filter(([, v]) => v).slice(0, 14).map(([k, v]) => (
              <div key={k} className="truncate"><span className="text-zinc-500">{k}:</span> {v}</div>
            ))}
          </div>
          <div className="text-xs text-zinc-500">{projects.map(([p, r]) => <div key={p}><b>{p}</b>: {r.join(", ")}</div>)}</div>
          {c.status === "new" && (
            <>
              <div className="flex items-center gap-2">
                <span className="text-xs text-zinc-500">Category</span>
                <Select value={cat} onChange={(e) => setCat(e.target.value)} className="h-8 text-xs">
                  {s?.categories.map((x) => <option key={x.prefix} value={x.prefix}>{x.prefix} - {x.name}</option>)}
                </Select>
              </div>
              {opts.isLoading ? <Spinner label="Finding build options…" /> : (
                <div className="space-y-1.5">
                  {(opts.data?.options ?? []).map((o: any, i: number) => (
                    <div key={i} className="flex items-center justify-between gap-3 rounded-md border border-zinc-200 bg-white px-3 py-2 dark:border-zinc-800 dark:bg-zinc-900">
                      <span className={cx("text-xs", o.mode === "lcsc" && "font-medium")}>{o.label}</span>
                      <Button size="sm" variant={i === 0 ? "primary" : "secondary"} icon={<Check className="size-3.5" />}
                        loading={accept.isPending && accept.variables?.mode === o.mode && accept.variables?.lcsc === o.lcsc}
                        onClick={() => accept.mutate({ mode: o.mode, lcsc: o.lcsc })}>Accept</Button>
                    </div>
                  ))}
                  {opts.data && opts.data.options.length === 0 && <div className="text-xs text-amber-600">No automatic build path (no LCSC #, not a recognizable passive, footprint missing). Add it manually via New Part.</div>}
                </div>
              )}
              <ErrorBox error={accept.error} />
              {accept.data && <div className="text-sm text-emerald-600">Created <Link className="font-mono underline" to={`/parts/${accept.data.ipn}`}>{accept.data.ipn}</Link></div>}
              <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} loading={reject.isPending} onClick={() => reject.mutate()}>Reject (don't import)</Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function AcceptAll({ count }: { count: number }) {
  const qc = useQueryClient();
  const [poll, setPoll] = useState(false);
  const st = useQuery({ queryKey: ["acceptall"], queryFn: () => api.get<any>("/api/import/accept-all"), refetchInterval: poll ? 1000 : false });
  const start = useMutation({ mutationFn: () => api.post("/api/import/accept-all", { mode: "auto" }), onSuccess: () => { setPoll(true); st.refetch(); } });
  const running = !!st.data?.running;
  useEffect(() => {
    if (running) setPoll(true);
    else if (poll) {
      setPoll(false);
      ["inbox", "parts", "summary", "git"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);
  if (running) return (
    <div className="flex items-center gap-2 text-sm">
      <Spinner label="" />
      <span className="tabular-nums">{st.data.done}/{st.data.total}</span>
      <span className="max-w-48 truncate text-xs text-zinc-500">{st.data.current}</span>
    </div>
  );
  return (
    <div className="flex items-center gap-2">
      {st.data?.total > 0 && !running && <span className="text-xs text-zinc-500">Last run: {st.data.created.length} created, {st.data.linked.length} linked, {st.data.failed.length} failed</span>}
      <Button variant="primary" icon={<CheckCheck className="size-4" />} disabled={!count} loading={start.isPending}
        onClick={() => confirm(`Accept all ${count} candidates using KiCad-first rules?\n\nKiCad stock symbol/footprint when one fits, else the design's own, else LCSC. Generic R/C get a real JLC part number.`) && start.mutate()}>
        Accept all ({count})
      </Button>
    </div>
  );
}
