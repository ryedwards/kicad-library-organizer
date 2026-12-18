import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Sigma, Search } from "lucide-react";
import { api, enc } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, ErrorBox, Input, Select, Tabs } from "../components/ui";

const PKGS = ["01005", "0201", "0402", "0603", "0805", "1206", "1210", "2010", "2512"];

export default function Passives() {
  const qc = useQueryClient();
  const [kind, setKind] = useState<"RES" | "CAP">("RES");
  const [pkg, setPkg] = useState("0402");
  const [mode, setMode] = useState<"list" | "series">("list");
  const [values, setValues] = useState("10k, 4.7k, 1k, 100k, 0R");
  const [series, setSeries] = useState("E12");
  const [from, setFrom] = useState("10");
  const [to, setTo] = useState("100k");
  const [basic, setBasic] = useState(true);
  const [probe, setProbe] = useState("10k");

  const preview = useMutation({ mutationFn: () => api.get<any>(`/api/passives/candidates?kind=${kind}&value=${enc(probe)}&package=${pkg}&prefer_basic=${basic}`) });
  const gen = useMutation({
    mutationFn: () => api.post<any>("/api/passives/generate", mode === "list"
      ? { kind, package: pkg, values: values.split(/[,\s]+/).filter(Boolean), prefer_basic: basic }
      : { kind, package: pkg, series, from, to, prefer_basic: basic }),
    onSuccess: () => ["parts", "summary", "git"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });

  return (
    <Page title="Passive generator" subtitle="Bulk-create atomic resistors and capacitors: KPL template symbol + KiCad IPC footprint & 3D + a real JLC/LCSC MPN">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Generate">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Tabs value={kind} onChange={(k) => { setKind(k); setValues(k === "RES" ? "10k, 4.7k, 1k, 100k, 0R" : "100nF, 1uF, 10uF, 10nF, 22pF"); setFrom(k === "RES" ? "10" : "10p"); setTo(k === "RES" ? "100k" : "1u"); setProbe(k === "RES" ? "10k" : "100nF"); }}
                tabs={[{ id: "RES", label: "Resistors" }, { id: "CAP", label: "Capacitors (MLCC)" }]} />
              <Select value={pkg} onChange={(e) => setPkg(e.target.value)}>{PKGS.map((p) => <option key={p}>{p}</option>)}</Select>
              <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={basic} onChange={(e) => setBasic(e.target.checked)} /> Prefer JLC Basic</label>
            </div>
            <Tabs value={mode} onChange={setMode} tabs={[{ id: "list", label: "Value list" }, { id: "series", label: "E-series range" }]} />
            {mode === "list" ? (
              <Input value={values} onChange={(e) => setValues(e.target.value)} placeholder="10k, 4k7, 100nF…" />
            ) : (
              <div className="flex items-center gap-2">
                <Select value={series} onChange={(e) => setSeries(e.target.value)}><option>E6</option><option>E12</option><option>E24</option></Select>
                <Input value={from} onChange={(e) => setFrom(e.target.value)} className="w-28" /> to
                <Input value={to} onChange={(e) => setTo(e.target.value)} className="w-28" />
              </div>
            )}
            <Button variant="primary" icon={<Sigma className="size-4" />} loading={gen.isPending} onClick={() => gen.mutate()}>Generate parts</Button>
            <p className="text-xs text-zinc-500">Parts whose LCSC number is already in the library are skipped. Each new part gets the cheapest in-stock JLC part for that value and package.</p>
            <ErrorBox error={gen.error} />
            {gen.data && (
              <div className="space-y-2 text-sm">
                <div><Badge tone="emerald">{gen.data.created.length} created</Badge> <Badge>{gen.data.skipped.length} already present</Badge> {gen.data.failed.length > 0 && <Badge tone="red">{gen.data.failed.length} failed</Badge>}</div>
                <div className="flex flex-wrap gap-1">{gen.data.created.map((c: any) => <Link key={c.ipn} to={`/parts/${c.ipn}`} className="font-mono text-xs text-emerald-600 hover:underline">{c.ipn}</Link>)}</div>
                {gen.data.failed.map((f: any, i: number) => <div key={i} className="text-xs text-red-500">{f.value}: {f.error}</div>)}
              </div>
            )}
          </div>
        </Card>
        <Card title="Preview candidates for one value">
          <div className="flex gap-2">
            <Input value={probe} onChange={(e) => setProbe(e.target.value)} />
            <Button icon={<Search className="size-4" />} loading={preview.isPending} onClick={() => preview.mutate()}>Look up</Button>
          </div>
          <ErrorBox error={preview.error} />
          {preview.data && (
            <table className="mt-3 w-full text-xs">
              <thead className="text-left text-zinc-500"><tr><th className="py-1">LCSC</th><th>MPN</th><th>Spec</th><th>Stock</th><th>$</th></tr></thead>
              <tbody>
                {preview.data.rows.map((r: any) => (
                  <tr key={r.lcsc} className="border-t border-zinc-100 dark:border-zinc-800">
                    <td className="py-1 font-mono">C{r.lcsc} {r.is_basic && <Badge tone="emerald">Basic</Badge>}{r.existing?.length > 0 && <Badge tone="sky">in KPL</Badge>}</td>
                    <td>{r.mfr}</td>
                    <td className="text-zinc-500">{kind === "RES" ? `${(r.tolerance_fraction ?? 0) * 100}% ${r.power_watts ?? ""}mW` : `${r.voltage_rating ?? ""}V ${r.temperature_coefficient ?? ""}`}</td>
                    <td className="tabular-nums">{r.stock?.toLocaleString()}</td>
                    <td className="tabular-nums">{r.price1}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </Page>
  );
}
