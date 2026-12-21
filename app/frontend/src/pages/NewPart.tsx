import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Search, Wand2, CheckCircle2, ExternalLink, Cpu, Footprints, Box, ArrowRight, Library } from "lucide-react";
import { BrowserItem, KicadBrowser } from "../components/KicadBrowser";
import { api, enc, Summary, SupplierPart, urls } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, Empty, ErrorBox, Input, Select, SevIcon, Spinner, SvgView, Tabs, cx } from "../components/ui";

type Conv = {
  lcsc: string; title: string; fields: Record<string, string>; recommended_symbol: string;
  symbols: Record<string, { name: string; text: string; notes: string[]; template?: string }>;
  footprint: { name: string; text: string; notes: string[] };
  model: null | { filename: string; placement: any };
  stock_footprints: { lib: string; name: string; ref: string; why: string; compare: { match: boolean; max_pos_err: number | null; max_size_err: number | null; reason?: string } }[];
  validation: { level: "ok" | "info" | "warn" | "error"; message: string }[];
  existing: string[];
  supplier?: SupplierPart;
  kicad_symbols: { lib: string; name: string; ref: string; why: string; check?: { exact: boolean } }[];
};

const SYM_LABEL: Record<string, string> = { template: "Template", clean: "Clean (regenerated)", converted: "LCSC converted" };

export default function NewPart() {
  const [sp, setSp] = useSearchParams();
  const [q, setQ] = useState(sp.get("q") ?? "");
  const [code, setCode] = useState<string | null>(sp.get("lcsc"));
  const search = useQuery({
    queryKey: ["supsearch", sp.get("q")], enabled: !!sp.get("q") && !code,
    queryFn: () => api.get<{ results: Record<string, SupplierPart[]>; errors: Record<string, string> }>(`/api/suppliers/search?q=${enc(sp.get("q")!)}&limit=6`),
  });
  const go = () => {
    const t = q.trim();
    if (/^C\d{3,}$/i.test(t)) { setCode(t.toUpperCase()); setSp({ lcsc: t.toUpperCase() }); return; }
    setCode(null);
    setSp({ q: t });
  };
  return (
    <Page title="New part" subtitle="Paste an LCSC number (C123…), a manufacturer part number, or a DigiKey / Mouser part number">
      <div className="mb-5 flex gap-2">
        <div className="relative max-w-xl flex-1">
          <Search className="absolute left-2.5 top-2.5 size-4 text-zinc-400" />
          <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()}
            placeholder="e.g. C38695, TJA1051T/3, 296-1234-1-ND" className="pl-8" />
        </div>
        <Button variant="primary" onClick={go} icon={<ArrowRight className="size-4" />}>Find</Button>
      </div>
      {code ? <Builder code={code} onBack={() => { setCode(null); setSp(q ? { q } : {}); }} /> : search.isFetching ? <Spinner label="Searching LCSC, DigiKey, Mouser…" /> :
        search.data ? <Results data={search.data} onPick={(c) => { setCode(c); setSp({ lcsc: c }); }} /> :
          <Empty icon={<Wand2 className="size-8" />} title="Find a part to add">
            LCSC parts come with symbol, footprint and 3D model, converted by KiLO's own EasyEDA engine: KLC-style symbols,
            IPC courtyards, cleaned silk, and 3D placement taken from the model geometry. Standard packages can use KiCad's
            generator footprints instead.
          </Empty>}
    </Page>
  );
}

function Results({ data, onPick }: { data: { results: Record<string, SupplierPart[]>; errors: Record<string, string> }; onPick: (lcsc: string) => void }) {
  const [finding, setFinding] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const findLcsc = async (mpn: string) => {
    setFinding(mpn);
    setErr(null);
    try {
      const r = await api.get<{ results: Record<string, SupplierPart[]> }>(`/api/suppliers/search?q=${enc(mpn)}&limit=5`);
      const hit = (r.results.lcsc ?? []).find((x) => x.mpn.toUpperCase() === mpn.toUpperCase()) ?? r.results.lcsc?.[0];
      if (hit) onPick(hit.pn); else setErr(`${mpn} is not stocked by LCSC - no EasyEDA CAD available. Try a vendor CAD ZIP or a different MPN.`);
    } finally { setFinding(null); }
  };
  const provs = Object.keys(data.results);
  return (
    <div className="space-y-4">
      <ErrorBox error={err ? new Error(err) : null} />
      {provs.length === 0 && <Empty title="No results">{Object.entries(data.errors).map(([k, v]) => <div key={k}>{k}: {v}</div>)}</Empty>}
      {provs.map((prov) => (
        <Card key={prov} title={<span className="capitalize">{prov}</span>} actions={data.errors[prov] && <span className="text-xs text-red-500">{data.errors[prov]}</span>} pad={false}>
          <table className="w-full text-sm">
            <tbody>
              {data.results[prov].map((r) => (
                <tr key={r.pn + r.mpn} className="border-t border-zinc-100 first:border-0 dark:border-zinc-800">
                  <td className="px-3 py-2"><div className="font-medium">{r.mpn}</div><div className="text-xs text-zinc-500">{r.manufacturer}</div></td>
                  <td className="max-w-md px-3 py-2 text-xs text-zinc-500">{r.description}</td>
                  <td className="px-3 py-2 text-xs">{r.package}</td>
                  <td className="px-3 py-2 text-xs tabular-nums">{r.stock?.toLocaleString() ?? "?"} pcs</td>
                  <td className="px-3 py-2 text-xs">{r.extra?.jlc_type && <Badge tone={r.extra.jlc_type === "Basic" ? "emerald" : "zinc"}>{r.extra.jlc_type}</Badge>}</td>
                  <td className="px-3 py-2 text-right">
                    {prov === "lcsc" ? <Button size="sm" variant="primary" onClick={() => onPick(r.pn)}>Use {r.pn}</Button>
                      : <Button size="sm" loading={finding === r.mpn} onClick={() => findLcsc(r.mpn)}>Find CAD on LCSC</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ))}
    </div>
  );
}

function Builder({ code, onBack }: { code: string; onBack: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const { data: c, isLoading, error } = useQuery({ queryKey: ["conv", code], queryFn: () => api.get<Conv>(`/api/lcsc/${enc(code)}/convert`), staleTime: Infinity });
  const [cat, setCat] = useState("");
  const [symMode, setSymMode] = useState("");
  const [fpChoice, setFpChoice] = useState<string>("lcsc");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [view3d, setView3d] = useState<"iso" | "top">("iso");
  const [kicadSyms, setKicadSyms] = useState<BrowserItem[]>([]);
  const [extraFps, setExtraFps] = useState<BrowserItem[]>([]);
  const [browse, setBrowse] = useState<null | "symbol" | "footprint">(null);
  useEffect(() => {
    if (!c) return;
    setCat(c.fields._category);
    const ks = (c.kicad_symbols ?? []).map((x) => ({ ...x, source: "stock" as const }));
    setKicadSyms(ks);
    // KiCad first: a stock symbol that fits wins over any converted one
    setSymMode(ks.length ? `kicad:${ks[0].ref}` : c.recommended_symbol);
    const best = c.stock_footprints.find((f) => f.compare.match);
    setFpChoice(best ? best.ref : "lcsc");
    const f = { ...c.fields };
    delete f._category;
    setFields(f);
  }, [c]);
  const nextIpn = useQuery({ queryKey: ["nextipn", cat], enabled: !!cat, queryFn: () => api.get<{ ipn: string }>(`/api/next-ipn/${cat}`) });
  const lookup = useMutation({
    mutationFn: () => api.get<{ results: Record<string, SupplierPart[]> }>(`/api/suppliers/search?q=${enc(fields.MPN)}&limit=5`),
    onSuccess: (r) => {
      const pick = (p: string) => (r.results[p] ?? []).find((x) => x.mpn.toUpperCase() === fields.MPN.toUpperCase());
      const dk = pick("digikey"), mo = pick("mouser");
      setFields((f) => ({ ...f, ...(dk ? { DigiKey_PN: dk.pn } : {}), ...(mo ? { Mouser_PN: mo.pn } : {}), ...(dk?.lifecycle ? { Lifecycle: dk.lifecycle } : {}) }));
    },
  });
  const create = useMutation({
    mutationFn: () => {
      const stockFp = c!.stock_footprints.find((f) => f.ref === fpChoice) ?? extraFps.find((f) => f.ref === fpChoice);
      const ks = symMode.startsWith("kicad:") ? symMode.slice(6) : null;
      return api.post<{ ipn: string }>("/api/parts", {
        category: cat, fields,
        symbol: ks ? { source: "stock", lib: ks.split(":")[0], name: ks.split(":")[1] } : { source: "lcsc", lcsc: code, mode: symMode, category: cat },
        footprint: stockFp ? { source: "stock", lib: stockFp.lib, name: stockFp.name } : { source: "lcsc", lcsc: code, category: cat },
      });
    },
    onSuccess: (r) => {
      ["parts", "summary", "git"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      nav(`/parts/${r.ipn}`);
    },
  });

  if (isLoading) return <Spinner label={`Converting ${code} (symbol, footprint, 3D)…`} />;
  if (error || !c) return <><ErrorBox error={error} /><Button className="mt-3" onClick={onBack}>Back</Button></>;
  const kicadSel = symMode.startsWith("kicad:") ? symMode.slice(6) : null;
  const sym = c.symbols[symMode] ?? c.symbols[c.recommended_symbol];
  const stockSel = c.stock_footprints.find((f) => f.ref === fpChoice) ?? extraFps.find((f) => f.ref === fpChoice);
  const symTabs = [
    ...kicadSyms.map((k) => ({ id: `kicad:${k.ref}`, label: <>KiCad {k.name}{k === kicadSyms[0] && " ★"}</> })),
    ...Object.keys(c.symbols).map((k) => ({ id: k, label: <>{SYM_LABEL[k] ?? k}{!kicadSyms.length && k === c.recommended_symbol && " ★"}</> })),
  ];

  return (
    <div className="space-y-4">
      {c.existing.length > 0 && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-900 dark:bg-amber-950/30">
          Already in the library as {c.existing.map((x) => <a key={x} className="font-mono text-emerald-700 underline" href={`/parts/${x}`}>{x}</a>)}.
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <div className="text-lg font-semibold">{c.fields.MPN}</div>
        <Badge>{c.fields.Manufacturer}</Badge>
        <Badge tone="sky">{code}</Badge>
        {c.fields.JLC_Type && <Badge tone={c.fields.JLC_Type === "Basic" ? "emerald" : "zinc"}>JLC {c.fields.JLC_Type}</Badge>}
        {c.supplier && <Badge tone={(c.supplier.stock ?? 0) > 0 ? "emerald" : "red"}>{(c.supplier.stock ?? 0).toLocaleString()} in stock</Badge>}
        {c.fields.Datasheet && <a className="inline-flex items-center gap-1 text-xs text-emerald-600 hover:underline" target="_blank" rel="noreferrer" href={c.fields.Datasheet}>Datasheet <ExternalLink className="size-3" /></a>}
        <div className="ml-auto flex items-center gap-2">
          <span className="text-sm text-zinc-500">Category</span>
          <Select value={cat} onChange={(e) => setCat(e.target.value)}>
            {s?.categories.map((x) => <option key={x.prefix} value={x.prefix}>{x.prefix} - {x.name}</option>)}
          </Select>
          <span className="font-mono text-sm text-zinc-500">→ {nextIpn.data?.ipn}</span>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={<span className="flex items-center gap-1.5"><Cpu className="size-4" />Symbol</span>}
          actions={<Button size="sm" variant="ghost" icon={<Library className="size-3.5" />} onClick={() => setBrowse("symbol")}>Browse KiCad…</Button>}>
          <div className="mb-2 overflow-x-auto"><Tabs value={symMode} onChange={setSymMode} tabs={symTabs} /></div>
          {kicadSel ? <>
            <SvgView url={urls.stockSymbolSvg(kicadSel.split(":")[0], kicadSel.split(":")[1])} className="h-64" />
            <Notes notes={[`KiCad library symbol ${kicadSel}${kicadSyms.find((k) => k.ref === kicadSel)?.why ? ` (${kicadSyms.find((k) => k.ref === kicadSel)!.why})` : ""} - copied into the library`]} />
          </> : <>
            <SvgView url="/api/render/symbol-text.svg" method="POST" body={{ text: sym.text, name: sym.name }} className="h-64" />
            <Notes notes={sym.notes} extra={sym.template ? [`Based on KiCad Device:${sym.template}`] : []} />
          </>}
        </Card>
        <Card title={<span className="flex items-center gap-1.5"><Footprints className="size-4" />Footprint</span>}
          actions={<Button size="sm" variant="ghost" icon={<Library className="size-3.5" />} onClick={() => setBrowse("footprint")}>Browse KiCad…</Button>}>
          {stockSel ? <SvgView url={urls.stockFootprintSvg(stockSel.lib, stockSel.name)} className="h-60" />
            : <SvgView url="/api/render/footprint-text.svg" method="POST" body={{ text: c.footprint.text }} className="h-60" />}
          <div className="mt-2 space-y-1">
            <FpOption id="lcsc" sel={fpChoice} onSel={setFpChoice} title={`LCSC, normalized: ${c.footprint.name}`} sub={c.footprint.notes.join(" · ")} />
            {c.stock_footprints.map((f) => (
              <FpOption key={f.ref} id={f.ref} sel={fpChoice} onSel={setFpChoice} title={`KiCad: ${f.ref}`}
                sub={f.compare.max_pos_err == null ? (f.compare.reason ?? "pad sets differ") : `land pattern Δpos ${f.compare.max_pos_err} mm, Δsize ${f.compare.max_size_err} mm`}
                good={f.compare.match} />
            ))}
            {extraFps.map((f) => <FpOption key={f.ref} id={f.ref} sel={fpChoice} onSel={setFpChoice} title={`KiCad: ${f.ref}`} sub="picked from the KiCad library" />)}
          </div>
        </Card>
        <Card title={<span className="flex items-center gap-1.5"><Box className="size-4" />3D (LCSC model on the library footprint)</span>}
          actions={<Tabs value={view3d} onChange={setView3d} tabs={[{ id: "iso", label: "Iso" }, { id: "top", label: "Top" }]} />}>
          {c.model ? <img src={urls.lcsc3d(code, view3d)} className="mx-auto h-72 object-contain" /> : <div className="grid h-72 place-items-center text-sm text-red-500">No 3D model available</div>}
          {stockSel && <div className="mt-1 text-xs text-zinc-500">The stock footprint brings its own KiCad 3D model.</div>}
        </Card>
        {browse === "symbol" && <KicadBrowser kind="symbol" title={`KiCad symbol for ${c.fields.MPN}`} suggestions={kicadSyms.length ? kicadSyms : undefined}
          initialQuery={kicadSyms.length ? "" : c.fields.MPN?.slice(0, 6)} onClose={() => setBrowse(null)}
          onPick={(it) => { setKicadSyms((k) => (k.some((x) => x.ref === it.ref) ? k : [...k, it])); setSymMode(`kicad:${it.ref}`); setBrowse(null); }} />}
        {browse === "footprint" && <KicadBrowser kind="footprint" title={`KiCad footprint for ${c.fields.MPN}`}
          suggestions={c.stock_footprints.length ? c.stock_footprints.map((f) => ({ lib: f.lib, name: f.name, ref: f.ref, why: f.why, source: "stock" as const })) : undefined}
          initialQuery={c.stock_footprints.length ? "" : (c.fields.Package ?? "").split(/[_\s(]/)[0]} onClose={() => setBrowse(null)}
          onPick={(it) => {
            if (it.source === "kpl") { alert("Pick a KiCad library footprint here; the library's own footprints can be assigned on the part page after creating it."); return; }
            if (!c.stock_footprints.some((f) => f.ref === it.ref)) setExtraFps((e) => (e.some((x) => x.ref === it.ref) ? e : [...e, it]));
            setFpChoice(it.ref); setBrowse(null);
          }} />}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Fields" className="lg:col-span-2" actions={<Button size="sm" loading={lookup.isPending} onClick={() => lookup.mutate()} disabled={!fields.MPN}>Find DigiKey / Mouser PNs</Button>}>
          <div className="grid gap-x-4 gap-y-2 sm:grid-cols-[150px_1fr]">
            {Object.entries(fields).map(([k, v]) => (
              <FieldLine key={k} k={k} v={v} onChange={(nv) => setFields({ ...fields, [k]: nv })} />
            ))}
          </div>
        </Card>
        <Card title="Validation">
          <ul className="space-y-1.5">
            {c.validation.map((v, i) => <li key={i} className="flex items-start gap-2 text-sm"><SevIcon s={v.level} className="mt-0.5 size-4 shrink-0" />{v.message}</li>)}
          </ul>
          <div className="mt-4 rounded-md bg-zinc-50 p-2 text-[11px] text-zinc-500 dark:bg-zinc-800/50">
            CAD source: JLCEDA/EasyEDA Official Library (easyeda.com · lceda.cn). Attribution is kept in the part's Source field.
          </div>
          <ErrorBox error={create.error} />
          <div className="mt-4 flex gap-2">
            <Button variant="ghost" onClick={onBack}>Cancel</Button>
            <Button variant="primary" className="flex-1" icon={<CheckCircle2 className="size-4" />} loading={create.isPending}
              disabled={!fields.MPN || !cat} onClick={() => create.mutate()}>Create {nextIpn.data?.ipn}</Button>
          </div>
        </Card>
      </div>
    </div>
  );
}

function FpOption({ id, sel, onSel, title, sub, good }: { id: string; sel: string; onSel: (s: string) => void; title: string; sub?: string; good?: boolean }) {
  return (
    <button onClick={() => onSel(id)}
      className={cx("w-full rounded-md border px-2.5 py-1.5 text-left text-xs", sel === id ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 hover:border-zinc-400 dark:border-zinc-800")}>
      <div className="flex items-center gap-1.5 font-medium">{good && <CheckCircle2 className="size-3.5 text-emerald-500" />}{title}</div>
      {sub && <div className="text-zinc-500">{sub}</div>}
    </button>
  );
}

function FieldLine({ k, v, onChange }: { k: string; v: string; onChange: (v: string) => void }) {
  return (
    <>
      <label className="pt-2 text-xs font-medium text-zinc-500">{k}</label>
      <Input value={v ?? ""} onChange={(e) => onChange(e.target.value)} />
    </>
  );
}

function Notes({ notes, extra = [] }: { notes: string[]; extra?: string[] }) {
  const all = [...extra, ...notes];
  if (!all.length) return null;
  return <ul className="mt-2 space-y-0.5 text-xs text-zinc-500">{all.map((n, i) => <li key={i}>• {n}</li>)}</ul>;
}
