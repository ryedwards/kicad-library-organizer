import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Download, DollarSign, Link2, FolderKanban } from "lucide-react";
import { api, enc } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, Empty, ErrorBox, Input, Spinner, Tabs, cx } from "../components/ui";

export default function Projects() {
  const { data: projects, isLoading } = useQuery({ queryKey: ["projects"], queryFn: () => api.get<any[]>("/api/projects") });
  const [sel, setSel] = useState<string | null>(null);
  return (
    <Page title="Projects & BOM" subtitle="Library compliance, live-priced BOMs, JLC exports and safe re-linking to library parts">
      {isLoading ? <Spinner /> : !projects?.length ? <Empty icon={<FolderKanban className="size-8" />} title="No KiCad projects found" /> : (
        <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
          <div className="space-y-1">
            {projects.map((p) => (
              <button key={p.dir} onClick={() => setSel(p.name)}
                className={cx("block w-full rounded-lg border px-3 py-2 text-left text-sm", sel === p.name ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 bg-white hover:border-zinc-400 dark:border-zinc-800 dark:bg-zinc-900")}>
                <div className="font-medium">{p.name}</div>
                <div className="truncate text-xs text-zinc-500">{p.dir}</div>
              </button>
            ))}
          </div>
          {sel ? <ProjectView name={sel} /> : <Empty title="Select a project" />}
        </div>
      )}
    </Page>
  );
}

function ProjectView({ name }: { name: string }) {
  const [tab, setTab] = useState<"audit" | "bom" | "relink">("audit");
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "audit", label: "Library compliance" }, { id: "bom", label: "BOM & cost" }, { id: "relink", label: "Re-link to library" }]} />
        <div className="flex gap-2">
          <a href={`/api/projects/${enc(name)}/jlc-bom.csv`}><Button size="sm" icon={<Download className="size-3.5" />}>JLC BOM</Button></a>
          <a href={`/api/projects/${enc(name)}/jlc-cpl.csv`}><Button size="sm" icon={<Download className="size-3.5" />}>JLC CPL</Button></a>
        </div>
      </div>
      {tab === "audit" && <Audit name={name} />}
      {tab === "bom" && <Bom name={name} />}
      {tab === "relink" && <Relink name={name} />}
    </div>
  );
}

function Audit({ name }: { name: string }) {
  const { data, isLoading } = useQuery({ queryKey: ["audit", name], queryFn: () => api.get<any>(`/api/projects/${enc(name)}/audit`) });
  if (isLoading || !data) return <Spinner />;
  const total = data.rows.length || 1;
  return (
    <Card>
      <div className="mb-3 flex items-center gap-4">
        <div className="text-3xl font-semibold tabular-nums">{data.compliance}%</div>
        <div className="flex h-3 flex-1 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
          <div className="bg-emerald-500" style={{ width: `${(100 * data.kpl) / total}%` }} />
          <div className="bg-sky-400" style={{ width: `${(100 * data.matchable) / total}%` }} />
          <div className="bg-red-400" style={{ width: `${(100 * data.orphan) / total}%` }} />
        </div>
        <div className="flex gap-1.5 text-xs"><Badge tone="emerald">{data.kpl} in library</Badge><Badge tone="sky">{data.matchable} matchable</Badge><Badge tone="red">{data.orphan} orphan</Badge></div>
      </div>
      <div className="scroll-thin max-h-[60vh] overflow-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-white text-left text-zinc-500 dark:bg-zinc-900"><tr><th className="py-1.5">Ref</th><th>Symbol</th><th>Value</th><th>MPN / LCSC</th><th>Status</th></tr></thead>
          <tbody>
            {data.rows.map((r: any) => (
              <tr key={r.ref} className="border-t border-zinc-100 dark:border-zinc-800">
                <td className="py-1 font-mono">{r.ref}</td><td className="text-zinc-500">{r.lib_id}</td><td>{r.value}</td>
                <td>{r.mpn} <span className="text-zinc-500">{r.lcsc}</span></td>
                <td>{r.status === "kpl" ? <Badge tone="emerald">library</Badge> : r.status === "matchable" ? <Link to={`/parts/${r.ipn}`}><Badge tone="sky">→ {r.ipn}</Badge></Link> : <Badge tone="red">orphan</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Bom({ name }: { name: string }) {
  const [qty, setQty] = useState(5);
  const [live, setLive] = useState(false);
  const { data, isFetching, error } = useQuery({ queryKey: ["bom", name, qty, live], queryFn: () => api.get<any>(`/api/projects/${enc(name)}/bom?qty=${qty}&live=${live}`) });
  return (
    <Card title={<span className="flex items-center gap-2">BOM {data && <span className="text-xs font-normal text-zinc-500">{data.unique} lines · {data.placements} placements · JLC basic {data.jlc_basic} / extended {data.jlc_extended}</span>}</span>}
      actions={<>
        <span className="text-xs text-zinc-500">Boards</span><Input type="number" min={1} value={qty} onChange={(e) => setQty(Math.max(1, Number(e.target.value)))} className="h-7 w-20 text-xs" />
        <Button size="sm" variant={live ? "primary" : "secondary"} icon={<DollarSign className="size-3.5" />} loading={isFetching && live} onClick={() => setLive(true)}>Live pricing</Button>
      </>}>
      <ErrorBox error={error} />
      {!data ? <Spinner /> : (
        <>
          {live && data.total != null && <div className="mb-3 text-lg font-semibold">Best-price total for {qty} boards: ${data.total.toFixed(2)} <span className="text-sm font-normal text-zinc-500">(${(data.total / qty).toFixed(2)} / board)</span></div>}
          <div className="scroll-thin max-h-[60vh] overflow-auto">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-white text-left text-zinc-500 dark:bg-zinc-900"><tr><th className="py-1.5">Qty</th><th>IPN</th><th>Refs</th><th>Value</th><th>MPN</th><th>LCSC</th>{live && <th>Best offer</th>}</tr></thead>
              <tbody>
                {data.lines.map((l: any, i: number) => (
                  <tr key={i} className="border-t border-zinc-100 align-top dark:border-zinc-800">
                    <td className="py-1 tabular-nums">{l.qty}</td>
                    <td>{l.ipn ? <Link className="font-mono text-emerald-600 hover:underline" to={`/parts/${l.ipn}`}>{l.ipn}</Link> : <Badge tone="red">not in library</Badge>}</td>
                    <td className="max-w-48 truncate" title={l.refs.join(", ")}>{l.refs.join(", ")}</td>
                    <td>{l.value}</td><td>{l.mpn}</td>
                    <td className="font-mono">{l.lcsc}{l.jlc_type === "Basic" && <Badge tone="emerald" className="ml-1">B</Badge>}</td>
                    {live && <td>{l.best ? <span>{l.best.provider} ${l.best.unit?.toFixed(4)} <span className="text-zinc-500">({l.best.stock?.toLocaleString()})</span></span> : <Badge tone="red">no stock</Badge>}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

function Relink({ name }: { name: string }) {
  const { data, isLoading, refetch } = useQuery({ queryKey: ["relink", name], queryFn: () => api.get<any>(`/api/projects/${enc(name)}/relink`) });
  const apply = useMutation({ mutationFn: () => api.post<any>(`/api/projects/${enc(name)}/relink`), onSuccess: () => refetch() });
  if (isLoading || !data) return <Spinner />;
  return (
    <Card title="Re-link instances to library parts" actions={<Button size="sm" variant="primary" icon={<Link2 className="size-3.5" />} disabled={!data.safe} loading={apply.isPending}
      onClick={() => confirm(`Rewrite ${data.safe} symbol instance(s) in ${name}'s schematics? Close the schematic in KiCad first; commit your project before running.`) && apply.mutate()}>Apply {data.safe} safe changes</Button>}>
      <p className="mb-3 text-xs text-zinc-500">Only instances whose library symbol has identical pin positions are rewritten automatically (wires stay connected). Others are listed for KiCad's <i>Change Symbol</i>.</p>
      <ErrorBox error={apply.error} />
      {apply.data && <div className="mb-2 text-sm text-emerald-600">Applied {apply.data.applied} changes.</div>}
      {!data.changes.length ? <div className="text-sm text-zinc-500">Nothing to re-link: no instances match library parts by MPN/LCSC yet.</div> : (
        <table className="w-full text-xs">
          <thead className="text-left text-zinc-500"><tr><th className="py-1">Ref</th><th>From</th><th>To</th><th>Mode</th></tr></thead>
          <tbody>{data.changes.map((c: any) => (
            <tr key={c.ref + c.sheet} className="border-t border-zinc-100 dark:border-zinc-800">
              <td className="py-1 font-mono">{c.ref}</td><td className="text-zinc-500">{c.from}</td><td className="font-mono">{c.to}</td>
              <td>{c.safe ? <Badge tone="emerald">auto</Badge> : <Badge tone="amber" title={c.reason}>manual</Badge>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </Card>
  );
}
