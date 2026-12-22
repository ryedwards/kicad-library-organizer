import { useCallback, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Save, Trash2, RefreshCw, ExternalLink, Box, Wand2, Search, Plus, X, ChevronLeft, ChevronRight, Library, Upload } from "lucide-react";
import { api, ApiError, enc, Issue, Part, Summary, SupplierPart, urls } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, ErrorBox, Input, SevIcon, Spinner, SvgView, Tabs, cx } from "../components/ui";
import { StepViewer } from "../components/StepViewer";
import { BrowserItem, KicadBrowser } from "../components/KicadBrowser";
import { AreaBadges } from "./Parts";
import { FindFill } from "../components/FindFill";

const FIELD_ORDER = ["Value", "MPN", "Manufacturer", "Description", "Specs", "Datasheet", "Package", "LCSC", "JLC_Type", "DigiKey_PN",
  "Mouser_PN", "Lifecycle", "RoHS", "Alt1_MPN", "Alt1_Manufacturer", "Source", "ki_keywords"];
const READONLY = new Set(["Reference", "Footprint", "IPN", "ki_fp_filters"]);
const isReadonly = (k: string) => READONLY.has(k) || k.endsWith("_Ignore");

/** Ordered IPN list for prev/next: the filtered Parts table the user came from, else all parts. */
export function usePartNav(ipn: string) {
  const { data: all } = useQuery({ queryKey: ["parts"], queryFn: () => api.get<Part[]>("/api/parts") });
  return useMemo(() => {
    try {
      const s = JSON.parse(sessionStorage.getItem("kpl-nav") || "null");
      if (s?.ids?.includes(ipn)) return s as { ids: string[]; search: string };
    } catch { /* ignore */ }
    return { ids: (all ?? []).map((p) => p.ipn), search: "" };
  }, [all, ipn]);
}

export default function PartDetail() {
  const { ipn = "" } = useParams();
  return <PartDetailView key={ipn} ipn={ipn} />;
}

function PartDetailView({ ipn }: { ipn: string }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: p, error, isLoading } = useQuery({ queryKey: ["part", ipn], queryFn: () => api.get<Part>(`/api/parts/${enc(ipn)}`) });
  const [fields, setFields] = useState<Record<string, string>>({});
  const [newKey, setNewKey] = useState("");
  const [view3d, setView3d] = useState<"iso" | "top" | "bottom" | "interactive">("iso");
  const [unit, setUnit] = useState(1);
  useEffect(() => { if (p) setFields(p.fields); }, [p]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["part", ipn] });
    qc.invalidateQueries({ queryKey: ["parts"] });
    qc.invalidateQueries({ queryKey: ["summary"] });
    qc.invalidateQueries({ queryKey: ["git"] });
  };
  const save = useMutation({
    mutationFn: (override?: Record<string, string>) => {
      const next = override ? { ...fields, ...override } : fields;
      const diff: Record<string, string | null> = {};
      for (const [k, v] of Object.entries(next)) if (p!.fields[k] !== v && !isReadonly(k)) diff[k] = v;
      for (const k of Object.keys(p!.fields)) if (!(k in next) && !isReadonly(k)) diff[k] = null;
      return api.put<Part>(`/api/parts/${enc(ipn)}/fields`, diff);
    },
    onSuccess: refresh,
  });
  const del = useMutation({
    mutationFn: () => api.del(`/api/parts/${enc(ipn)}`),
    onSuccess: () => { refresh(); nav("/parts"); },
  });
  const ignore = useMutation({
    mutationFn: ({ code, on }: { code: string; on: boolean }) => api.put(`/api/parts/${enc(ipn)}/ignore/${enc(code)}`, { ignore: on }),
    onSuccess: refresh,
  });
  const no3dIgnored = !!p?.ignored?.some((i) => i.code === "no_3d");
  const fix3d = useMutation({ mutationFn: (force: boolean = false) => api.post(`/api/parts/${enc(ipn)}/model`, { source: "lcsc", force }), onSuccess: refresh });
  // 409: LCSC's pads don't line up with ours, but the model can still be attached and checked in the 3D view
  const canForce3d = fix3d.error instanceof ApiError && fix3d.error.status === 409;
  const [symOpen, setSymOpen] = useState(false);
  const symSug = useQuery({ queryKey: ["symsug", ipn], enabled: symOpen, queryFn: () => api.get<BrowserItem[]>(`/api/parts/${enc(ipn)}/suggest/symbols`) });
  const setSym = useMutation({
    mutationFn: (it: BrowserItem) => api.put(`/api/parts/${enc(ipn)}/symbol`, { source: "stock", lib: it.lib, name: it.name }),
    onSuccess: () => { setSymOpen(false); refresh(); },
  });

  const pnav = usePartNav(ipn);
  const idx = pnav.ids.indexOf(ipn);
  const prev = idx > 0 ? pnav.ids[idx - 1] : null;
  const next = idx >= 0 && idx < pnav.ids.length - 1 ? pnav.ids[idx + 1] : null;
  const isDirty = !!p && JSON.stringify(fields) !== JSON.stringify(p.fields);
  const go = useCallback((to: string | null) => {
    if (!to) return;
    if (isDirty && !confirm("Discard unsaved field changes?")) return;
    nav(`/parts/${to}`, { replace: true });
  }, [isDirty, nav]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.altKey || e.ctrlKey || e.metaKey || document.querySelector("[data-kpl-modal]")) return;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      if (e.key === "ArrowLeft" || e.key === "k") go(prev);
      else if (e.key === "ArrowRight" || e.key === "j") go(next);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [go, prev, next]);

  if (isLoading) return <Spinner />;
  if (error || !p) return <Page title={ipn}><ErrorBox error={error ?? new Error("not found")} /></Page>;

  const dirty = JSON.stringify(fields) !== JSON.stringify(p.fields);
  const keys = [...FIELD_ORDER.filter((k) => k in fields), ...Object.keys(fields).filter((k) => !FIELD_ORDER.includes(k) && !isReadonly(k))];
  const modelFile = p.models.find((m) => m.exists && m.in_kpl)?.file;

  return (
    <Page
      title={`${p.ipn}  ·  ${p.fields.MPN || p.fields.Value || ""}`}
      subtitle={p.fields.Description}
      actions={<>
        <Button variant="ghost" icon={<ArrowLeft className="size-4" />} onClick={() => nav(`/parts${pnav.search ? `?${pnav.search}` : ""}`)}>List</Button>
        <div className="flex items-center rounded-md border border-zinc-300 dark:border-zinc-700">
          <button title="Previous part (←)" disabled={!prev} onClick={() => go(prev)} className="rounded-l-md p-2 hover:bg-zinc-100 disabled:opacity-30 dark:hover:bg-zinc-800"><ChevronLeft className="size-4" /></button>
          <span className="min-w-16 px-1 text-center text-xs tabular-nums text-zinc-500">{idx >= 0 ? `${idx + 1} / ${pnav.ids.length}` : "—"}</span>
          <button title="Next part (→)" disabled={!next} onClick={() => go(next)} className="rounded-r-md p-2 hover:bg-zinc-100 disabled:opacity-30 dark:hover:bg-zinc-800"><ChevronRight className="size-4" /></button>
        </div>
        <Button variant="danger" icon={<Trash2 className="size-4" />} loading={del.isPending}
          onClick={() => confirm(`Delete ${p.ipn} from the library? (footprint and 3D files are kept)`) && del.mutate()}>Delete</Button>
      </>}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <AreaBadges p={p} />
        <Badge tone={p.score >= 90 ? "emerald" : p.score >= 70 ? "amber" : "red"}>health {p.score}</Badge>
        <CategoryPicker p={p} />
        {p.fields.JLC_Type && <Badge tone={p.fields.JLC_Type === "Basic" ? "emerald" : "zinc"}>JLC {p.fields.JLC_Type}</Badge>}
        {p.fields.Lifecycle && <Badge tone={/obsolete|nrnd|last/i.test(p.fields.Lifecycle) ? "red" : "zinc"}>{p.fields.Lifecycle}</Badge>}
        {p.fields.Datasheet?.startsWith("http") && (
          <a href={p.fields.Datasheet} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-emerald-600 hover:underline">
            Datasheet <ExternalLink className="size-3" />
          </a>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Symbol" actions={<>
          {p.units > 1 && <Tabs value={String(unit)} onChange={(v) => setUnit(Number(v))} tabs={Array.from({ length: p.units }, (_, i) => ({ id: String(i + 1), label: `Unit ${String.fromCharCode(65 + i)}` }))} />}
          <Button size="sm" variant="ghost" icon={<Library className="size-3.5" />} onClick={() => setSymOpen(true)}>Change</Button>
        </>}>
          <SvgView url={urls.symbolSvg(p.ipn, unit) + `&v=${enc(JSON.stringify(p.fields).length + "")}`} className="h-72" />
        </Card>
        <Card title={<span className="flex items-center gap-2">Footprint {p.footprint && <span className="font-mono text-xs font-normal text-zinc-500">{p.footprint_ref}</span>}</span>}>
          {p.footprint ? <SvgView url={urls.footprintSvg(p.footprint_ref)} className="h-72" /> : (
            <MissingBox text={p.footprint_ref ? `${p.footprint_ref} is not in the library` : "No footprint assigned"}>
              <FootprintPicker ipn={p.ipn} onDone={refresh} />
            </MissingBox>
          )}
        </Card>
        <Card title="3D model" actions={p.footprint && p.models.length > 0 && (
          <Tabs value={view3d} onChange={setView3d} tabs={[{ id: "iso", label: "Iso" }, { id: "top", label: "Top" }, { id: "bottom", label: "Bottom" }, ...(modelFile ? [{ id: "interactive" as const, label: "3D" }] : [])]} />)}>
          {p.footprint && p.models.some((m) => m.exists) ? (
            view3d === "interactive" && modelFile ? <StepViewer url={urls.model(modelFile)} className="h-72" /> :
              <img src={urls.footprint3d(p.footprint_ref, view3d, p.models.map((m) => m.offset.join() + m.rotate.join()).join())} className="mx-auto h-72 object-contain" alt="3D render" />
          ) : (
            no3dIgnored ? (
              <div className="flex h-72 flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-zinc-300 p-4 text-center dark:border-zinc-700">
                <Box className="size-8 text-zinc-400" />
                <div className="text-sm text-zinc-500">No 3D model: not needed for this part</div>
                <button className="text-xs text-emerald-600 hover:underline" disabled={ignore.isPending}
                  onClick={() => ignore.mutate({ code: "no_3d", on: false })}>it does need one</button>
              </div>
            ) :
            <MissingBox text="No 3D model">
              <div className="flex flex-wrap justify-center gap-2">
                {p.fields.LCSC && <Button size="sm" icon={<Wand2 className="size-3.5" />} loading={fix3d.isPending && !fix3d.variables} onClick={() => fix3d.mutate(false)}>Fetch from LCSC</Button>}
                {p.footprint && <UploadModel ipn={p.ipn} onDone={refresh} />}
              </div>
              <ErrorBox error={fix3d.error} />
              {canForce3d && <Button size="sm" loading={fix3d.isPending && fix3d.variables} onClick={() => fix3d.mutate(true)}>Attach LCSC's model anyway</Button>}
              <button className="text-xs text-zinc-500 hover:text-zinc-700 hover:underline dark:hover:text-zinc-300" disabled={ignore.isPending}
                title="For mounting holes, fiducials, test points, logos... Stops counting it as missing (saved in the library)."
                onClick={() => ignore.mutate({ code: "no_3d", on: true })}>This part doesn't need a 3D model</button>
            </MissingBox>
          )}
          {p.models.length > 0 && <ModelAdjust key={p.models[0].path} p={p} onDone={refresh} />}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Fields" actions={<>
          {dirty && <Button size="sm" variant="ghost" onClick={() => setFields(p.fields)}>Revert</Button>}
          <Button size="sm" variant="primary" icon={<Save className="size-3.5" />} disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>
        </>}>
          <ErrorBox error={save.error} />
          <div className="grid gap-x-4 gap-y-2 sm:grid-cols-[150px_1fr]">
            <label className="pt-2 text-xs font-medium text-zinc-500">IPN</label>
            <div className="pt-2 font-mono text-sm">{p.ipn}</div>
            <label className="pt-2 text-xs font-medium text-zinc-500">Footprint</label>
            <div className="flex items-center gap-2 pt-1 font-mono text-sm">{p.footprint_ref || "—"}<FootprintPicker ipn={p.ipn} onDone={refresh} compact /></div>
            {keys.map((k) => (
              <FieldRow key={k} k={k} v={fields[k] ?? ""} changed={fields[k] !== p.fields[k]}
                onChange={(v) => setFields({ ...fields, [k]: v })}
                onRemove={() => { const n = { ...fields }; delete n[k]; setFields(n); }} />
            ))}
            <div className="col-span-full mt-1 flex gap-2">
              <Input placeholder="Add field (e.g. Voltage, Alt2_MPN)" value={newKey} onChange={(e) => setNewKey(e.target.value)} className="max-w-64" />
              <Button size="md" icon={<Plus className="size-4" />} disabled={!newKey.trim() || newKey in fields}
                onClick={() => { setFields({ ...fields, [newKey.trim()]: "" }); setNewKey(""); }}>Add</Button>
            </div>
          </div>
        </Card>
        <div className="space-y-4">
          <Card title="Health checklist">
            {p.issues.some((i) => i.action === "fill") && (
              <div className="mb-3 flex items-center justify-between gap-2 rounded-lg bg-emerald-50 px-3 py-2 dark:bg-emerald-950/30">
                <span className="text-xs text-emerald-900 dark:text-emerald-200">{p.issues.filter((i) => i.action === "fill").length} of these can be filled from the suppliers</span>
                <FindFill ipn={p.ipn} fields={fields} saving={save.isPending} onApply={(f) => save.mutate(f)} label="Find & fill" />
              </div>
            )}
            {p.issues.length === 0 ? <div className="flex items-center gap-2 text-sm text-emerald-600"><SevIcon s="ok" /> All checks pass</div> : (
              <ul className="space-y-1.5">
                {p.issues.map((i, n) => (
                  <li key={n} className="group flex items-start gap-2 text-sm"><SevIcon s={i.severity} className="mt-0.5 size-4 shrink-0" />
                    <div className="min-w-0 flex-1"><div className="flex items-start justify-between gap-2"><span>{i.message}</span>
                      {i.code !== "duplicate" && <button className="shrink-0 text-xs text-zinc-400 hover:text-zinc-700 hover:underline dark:hover:text-zinc-200"
                        title="Doesn't apply to this part: stop flagging it (saved in the library, so everyone sees the same)"
                        disabled={ignore.isPending} onClick={() => ignore.mutate({ code: i.code, on: true })}>ignore</button>}</div>
                      {i.hint && <div className="text-xs text-zinc-500">{i.hint}</div>}
                      {i.action === "courtyard" && <CourtyardFix p={p} onDone={refresh} />}
                      {i.action === "recategorize" && i.suggest && <CategoryPicker p={p} to={i.suggest} />}
                      {i.action === "crosscheck" && <CrossCheckFix p={p} issue={i} first={p.issues.find((x) => x.action === "crosscheck") === i} onDone={refresh} />}
                      {i.action === "merge" && i.group && <Link to={`/duplicates?ipns=${i.group.map(enc).join(",")}`} className="text-xs font-medium text-emerald-600 hover:underline">Resolve merge →</Link>}</div></li>
                ))}
              </ul>
            )}
          {!!p.ignored?.length && (
              <div className="mt-3 border-t border-zinc-200 pt-2 text-xs text-zinc-500 dark:border-zinc-800">
                <div className="mb-1 font-medium">Ignored for this part</div>
                <ul className="space-y-1">
                  {p.ignored.map((i) => (
                    <li key={i.code} className="flex items-center justify-between gap-2">
                      <span className="line-through decoration-zinc-400/60">{i.message}</span>
                      <button className="shrink-0 text-emerald-600 hover:underline" disabled={ignore.isPending}
                        onClick={() => ignore.mutate({ code: i.code, on: false })}>check again</button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>
          {p.issues.some((i) => i.action === "pinmap") && <PinMapPanel p={p} dirty={dirty} onDone={refresh} />}
          {(p.category === "RES" || p.category === "CAP") && <PickPanel p={p} dirty={dirty} onDone={refresh} />}
          {(p.category === "RES" || p.category === "CAP") && <DistiPanel p={p} dirty={dirty} onDone={refresh} />}
          <LivePanel p={p} onApply={(f) => setFields({ ...fields, ...f })} fill={<FindFill ipn={p.ipn} fields={fields} saving={save.isPending} onApply={(f) => save.mutate(f)} label="Find & fill" variant="secondary" />} />
          <Card title="Where used">
            {p.where_used?.length ? p.where_used.map((w) => (
              <div key={w.project} className="text-sm"><span className="font-medium">{w.project}</span> <span className="text-zinc-500">{w.refs.join(", ")}</span></div>
            )) : <div className="text-sm text-zinc-500">Not used in any scanned project yet.</div>}
            {p.footprint_used_by && p.footprint_used_by.length > 1 && (
              <div className="mt-2 text-xs text-zinc-500">Footprint shared with: {p.footprint_used_by.filter((x) => x !== p.ipn).map((x) => <Link key={x} className="mr-1 text-emerald-600 hover:underline" to={`/parts/${x}`}>{x}</Link>)}</div>
            )}
          </Card>
        </div>
      </div>

      {symOpen && (
        <KicadBrowser kind="symbol" ipn={p.ipn} title={`KiCad symbol for ${p.ipn}`} pickLabel="Use this symbol (keeps all fields)"
          suggestions={symSug.data} initialQuery="" busy={setSym.isPending} error={setSym.error}
          onClose={() => setSymOpen(false)} onPick={(it) => setSym.mutate(it)} />
      )}
      {p.pins && p.pins.length > 0 && (
        <Card className="mt-4" title={`Pins (${p.pins.length})`} pad={false}>
          <div className="scroll-thin max-h-72 overflow-auto">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-zinc-50 text-left text-zinc-500 dark:bg-zinc-900"><tr><th className="px-3 py-1.5">#</th><th className="px-3">Name</th><th className="px-3">Type</th><th className="px-3">Unit</th><th className="px-3">Pad</th></tr></thead>
              <tbody>
                {p.pins.map((pin, i) => {
                  const hasPad = p.footprint?.pad_numbers.includes(pin.number);
                  return (
                    <tr key={i} className="border-t border-zinc-100 dark:border-zinc-800">
                      <td className="px-3 py-1 font-mono">{pin.number}</td><td className="px-3">{pin.name}{pin.hidden && <Badge className="ml-1">hidden</Badge>}</td>
                      <td className="px-3 text-zinc-500">{pin.etype}</td><td className="px-3 text-zinc-500">{pin.unit || "all"}</td>
                      <td className="px-3">{p.footprint ? (hasPad ? <SevIcon s="ok" className="size-3.5" /> : <SevIcon s="error" className="size-3.5" />) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </Page>
  );
}

function FieldRow({ k, v, changed, onChange, onRemove }: { k: string; v: string; changed: boolean; onChange: (v: string) => void; onRemove: () => void }) {
  return (
    <>
      <label className={cx("pt-2 text-xs font-medium", changed ? "text-amber-600" : "text-zinc-500")}>{k}</label>
      <div className="flex items-center gap-1">
        <Input value={v} onChange={(e) => onChange(e.target.value)} className={cx(changed && "border-amber-400")} />
        {!["Value", "MPN", "Manufacturer", "Description", "Datasheet"].includes(k) && (
          <button onClick={onRemove} title="Remove field" className="rounded p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-red-500 dark:hover:bg-zinc-800"><X className="size-3.5" /></button>
        )}
      </div>
    </>
  );
}

/** The category badge doubles as the way to move a part: new IPN in the chosen category, old IPN retired. */
function CategoryPicker({ p, to }: { p: Part; to?: string }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const move = useMutation({
    mutationFn: (prefix: string) => api.post<{ ipn: string }>(`/api/parts/${enc(p.ipn)}/category`, { prefix }),
    onSuccess: (r) => {
      ["parts", "summary", "git", "part", "dupes"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      nav(`/parts/${enc(r.ipn)}`, { replace: true });
    },
  });
  const go = (prefix: string) => {
    const name = s?.categories.find((c) => c.prefix === prefix)?.name ?? prefix;
    if (confirm(`Move ${p.ipn} to ${name}?\n\nIt gets a new ${prefix}- IPN. ${p.ipn} is retired, never reused, and resolves to `
      + `the new IPN, so designs that use it keep working (Projects -> Re-link updates them).`)) move.mutate(prefix);
  };
  if (to) {
    const name = s?.categories.find((c) => c.prefix === to)?.name ?? to;
    return (<div className="mt-1 text-xs">
      <button className="font-medium text-emerald-600 hover:underline" disabled={move.isPending} onClick={() => go(to)}>
        {move.isPending ? "moving…" : `Move to ${name}`}</button>
      <ErrorBox error={move.error} />
    </div>);
  }
  return (
    <span className="relative inline-flex items-center">
      <button onClick={() => setOpen(!open)} title="Category: click to move this part to another one">
        <Badge>{p.lib} ▾</Badge></button>
      {open && s && (
        <select autoFocus className="absolute left-0 top-7 z-20 rounded-md border border-zinc-300 bg-white p-1 text-xs dark:border-zinc-700 dark:bg-zinc-900"
          size={Math.min(14, s.categories.length)} defaultValue={p.category ?? ""} disabled={move.isPending}
          onBlur={() => setOpen(false)}
          onChange={(e) => { setOpen(false); if (e.target.value !== p.category) go(e.target.value); }}>
          {s.categories.map((c) => <option key={c.prefix} value={c.prefix}>{c.prefix} - {c.name}</option>)}
        </select>
      )}
      {move.isPending && <Spinner />}
      <ErrorBox error={move.error} />
    </span>
  );
}

/** Supplier listings that don't match: re-fetch them, or record a second source as an approved alternate. */
function CrossCheckFix({ p, issue, first, onDone }: { p: Part; issue: Issue; first: boolean; onDone: () => void }) {
  const recheck = useMutation({ mutationFn: () => api.post(`/api/parts/${enc(p.ipn)}/crosscheck`), onSuccess: onDone });
  const outOfSpec = p.issues.some((x) => x.code === "supplier_spec_mismatch" && x.supplier === issue.supplier);
  const addAlt = useMutation({
    mutationFn: () => {
      let n = 1;
      while ((p.fields[`Alt${n}_MPN`] ?? "").trim()) n++;
      return api.put(`/api/parts/${enc(p.ipn)}/fields`, { [`Alt${n}_MPN`]: issue.mpn, [`Alt${n}_Manufacturer`]: issue.manufacturer ?? "" });
    },
    onSuccess: onDone,
  });
  return (
    <div className="mt-1 flex flex-wrap items-center gap-3 text-xs">
      {issue.code === "supplier_other_mpn" && issue.mpn && outOfSpec && (
        <span className="text-zinc-500">It's out of spec too, so don't add it as an alternate: replace the {({ lcsc: "LCSC", digikey: "DigiKey", mouser: "Mouser" } as Record<string, string>)[issue.supplier ?? ""] ?? issue.supplier} number.</span>
      )}
      {issue.code === "supplier_other_mpn" && issue.mpn && !outOfSpec && (
        <button className="font-medium text-emerald-600 hover:underline" disabled={addAlt.isPending}
          title="It's an acceptable second source: record it as AltN_MPN / AltN_Manufacturer"
          onClick={() => confirm(`Record ${issue.manufacturer ?? ""} ${issue.mpn} as an approved alternate for ${p.ipn}?`) && addAlt.mutate()}>
          Add {issue.mpn} as an alternate</button>
      )}
      {first && <button className="font-medium text-emerald-600 hover:underline" disabled={recheck.isPending} onClick={() => recheck.mutate()}>
        {recheck.isPending ? "checking suppliers…" : "Re-check suppliers"}</button>}
      <ErrorBox error={recheck.error ?? addAlt.error} />
    </div>
  );
}

function MissingBox({ text, children }: { text: string; children?: React.ReactNode }) {
  return (
    <div className="flex h-72 flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed border-red-300 bg-red-50/50 p-4 text-center dark:border-red-900 dark:bg-red-950/20">
      <Box className="size-8 text-red-400" />
      <div className="text-sm font-medium text-red-600 dark:text-red-400">{text}</div>
      <div className="flex flex-col items-center gap-2">{children}</div>
    </div>
  );
}

type PickCand = { lcsc: string; mpn: string; manufacturer: string; jlc_type: string; stock: number | null; price: number | null; description: string };
type PickPlan = { ipn: string; status: "ok" | "duplicate" | "skip" | "error"; reason?: string; value?: string; package?: string;
  choice?: PickCand; candidates: PickCand[]; fields?: Record<string, string>; duplicate_of?: string };

/** Generic R/C -> real orderable part, the LCSC way: JLC Basic, else Preferred, else the most stock. */
function PickPanel({ p, dirty, onDone }: { p: Part; dirty: boolean; onDone: () => void }) {
  const nav = useNavigate();
  const [on, setOn] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const { data, isFetching, error } = useQuery({
    queryKey: ["autopick", p.ipn, sel], enabled: on,
    queryFn: () => api.get<PickPlan>(`/api/parts/${enc(p.ipn)}/autopick?force=true${sel ? `&lcsc=${enc(sel)}` : ""}`),
  });
  const apply = useMutation({
    mutationFn: () => api.post<PickPlan>(`/api/parts/${enc(p.ipn)}/autopick`, { lcsc: data?.choice?.lcsc, force: true }),
    onSuccess: () => { setOn(false); setSel(null); onDone(); },
  });
  const merge = useMutation({
    mutationFn: (keep: string) => api.post(`/api/parts/${enc(p.ipn)}/merge-into`, { keep }),
    onSuccess: (_d, keep) => { onDone(); nav(`/parts/${keep}`, { replace: true }); },
  });
  const has = !!p.fields.MPN;
  return (
    <Card title="LCSC pick" actions={!on && <Button size="sm" variant={has ? "secondary" : "primary"} icon={<Wand2 className="size-3.5" />} onClick={() => setOn(true)}>{has ? "Compare" : "Auto-pick"}</Button>}>
      {!on ? (
        <div className="text-sm text-zinc-500">
          {has ? <>Has MPN <span className="font-mono">{p.fields.MPN}</span>. Compare with the best JLC part for this value and size.</>
            : <>Finds <b>{p.fields.Value}</b> in this footprint's size on LCSC: the JLC <b>Basic</b> part, or the one with the most stock.</>}
        </div>
      ) : isFetching && !data ? <Spinner label="Searching LCSC…" /> : (
        <div className="space-y-2 text-sm">
          <ErrorBox error={error || apply.error || merge.error} />
          {data && <div className="text-xs text-zinc-500">{data.value} · {data.package}{data.reason ? ` · ${data.reason}` : ""}</div>}
          {data?.candidates.map((c) => {
            const chosen = data.choice?.lcsc === c.lcsc;
            return (
              <button key={c.lcsc} onClick={() => setSel(c.lcsc)}
                className={cx("block w-full rounded-lg border p-2 text-left", chosen ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 hover:border-zinc-400 dark:border-zinc-800")}>
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-xs">{c.mpn}</span>
                  <Badge tone={c.jlc_type === "Basic" ? "emerald" : c.jlc_type === "Preferred" ? "sky" : "zinc"}>{c.jlc_type || "?"}</Badge>
                </div>
                <div className="mt-0.5 flex justify-between text-xs text-zinc-500">
                  <span>{c.lcsc} · {c.manufacturer}</span><span>{(c.stock ?? 0).toLocaleString()} in stock</span>
                </div>
              </button>
            );
          })}
          {data?.status === "duplicate" && data.duplicate_of && (
            <div className="rounded-lg bg-amber-50 p-2 text-xs dark:bg-amber-950/30">
              This is the same orderable part as <Link className="font-medium text-emerald-600 hover:underline" to={`/parts/${data.duplicate_of}`}>{data.duplicate_of}</Link>.
              <div className="mt-1.5"><Button size="sm" loading={merge.isPending} onClick={() => confirm(`Delete ${p.ipn} and use ${data.duplicate_of} instead?`) && merge.mutate(data.duplicate_of!)}>Merge into {data.duplicate_of}</Button></div>
            </div>
          )}
          <div className="flex gap-2 pt-1">
            {data?.status === "ok" && <Button size="sm" variant="primary" loading={apply.isPending} disabled={dirty} title={dirty ? "Save or revert your field edits first" : ""}
              onClick={() => apply.mutate()}>Use {data.choice?.lcsc}</Button>}
            <Button size="sm" variant="ghost" onClick={() => { setOn(false); setSel(null); }}>Close</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

type DCand = { provider: string; pn: string; mpn: string; manufacturer: string; stock: number; price: number | null; url: string };
type DPlan = { status: string; reason?: string; package?: string; need?: Record<string, number | string>; fields: Record<string, string>;
  providers: Record<string, { candidates: DCand[]; choice?: DCand; reason?: string; error?: string }> };

/** DigiKey / Mouser numbers for a generic R/C: the in-spec part (value, size, voltage, dielectric, tolerance) with the most stock. */
function CourtyardFix({ p, onDone }: { p: Part; onDone: () => void }) {
  const m = useMutation({ mutationFn: () => api.post<{ result: string | null; also_used_by: string[] }>(`/api/parts/${enc(p.ipn)}/courtyard`), onSuccess: () => onDone() });
  const others = (p.footprint_used_by ?? []).filter((i) => i !== p.ipn);
  return (
    <div className="mt-1 flex items-center gap-2">
      <Button size="sm" loading={m.isPending} onClick={() => m.mutate()}>Draw courtyard</Button>
      {others.length > 0 && <span className="text-xs text-zinc-500">footprint shared with {others.join(", ")}</span>}
      <ErrorBox error={m.error} />
    </div>
  );
}

type PinMap = {
  footprint: string;
  rows: { pin: string; name: string; type: string; pads: number }[];
  loose_pads: { pad: string; count: number }[];
  suggestions: { pin: string; name: string; pad: string; pad_count: number; reason: string }[];
  shared_with: string[];
};

function PinMapPanel({ p, dirty, onDone }: { p: Part; dirty: boolean; onDone: () => void }) {
  const { data, error } = useQuery({ queryKey: ["pinmap", p.ipn, p.issues.length], queryFn: () => api.get<PinMap>(`/api/parts/${enc(p.ipn)}/pinmap`) });
  const [edit, setEdit] = useState<Record<string, string>>({});
  useEffect(() => { if (data) setEdit(Object.fromEntries(data.suggestions.map((s) => [s.pin, s.pad]))); }, [data]);
  const renames = Object.fromEntries(Object.entries(edit).filter(([k, v]) => v && v !== k));
  const apply = useMutation({
    mutationFn: () => api.post(`/api/parts/${enc(p.ipn)}/pinmap`, { renames }),
    onSuccess: () => onDone(),
  });
  if (!data) return <Card title="Pin ↔ pad map"><ErrorBox error={error} />{!error && <Spinner label="Reading pins…" />}</Card>;
  const bad = data.rows.filter((r) => !r.pads);
  const free = data.loose_pads.map((l) => l.pad);
  return (
    <Card title="Pin ↔ pad map">
      <div className="space-y-3 text-sm">
        <div className="text-xs text-zinc-500">KiCad connects a symbol pin to every footprint pad with the <b>same number</b>. Renumber the symbol pin to the pad it belongs to; the footprint isn't touched{data.shared_with.length ? ` (it's also used by ${data.shared_with.join(", ")})` : ""}.</div>
        {bad.length > 0 && (
          <table className="w-full text-xs">
            <thead><tr className="text-left text-zinc-500"><th className="pb-1">Pin</th><th>Name</th><th>Connect to pad</th></tr></thead>
            <tbody>
              {bad.map((r) => {
                const s = data.suggestions.find((x) => x.pin === r.pin);
                return (
                  <tr key={r.pin} className="align-top">
                    <td className="py-1 font-mono text-red-600">{r.pin}</td>
                    <td className="py-1">{r.name}</td>
                    <td className="py-1">
                      <select className="rounded border border-zinc-300 bg-transparent px-1 py-0.5 font-mono dark:border-zinc-700" value={edit[r.pin] ?? ""}
                        onChange={(e) => setEdit({ ...edit, [r.pin]: e.target.value })}>
                        <option value="">leave unconnected</option>
                        {free.map((f) => <option key={f} value={f}>{f} ({data.loose_pads.find((l) => l.pad === f)!.count} pad{data.loose_pads.find((l) => l.pad === f)!.count > 1 ? "s" : ""})</option>)}
                      </select>
                      {s && edit[r.pin] === s.pad && <div className="text-zinc-500">suggested: {s.reason}</div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {data.loose_pads.length > 0 && (
          <div className="text-xs">Pads with no pin: {data.loose_pads.map((l) => <span key={l.pad} className={cx("mr-1.5 font-mono", Object.values(edit).includes(l.pad) ? "text-emerald-600" : "text-amber-600")}>{l.pad}{l.count > 1 ? `×${l.count}` : ""}</span>)}</div>
        )}
        <details className="text-xs"><summary className="cursor-pointer text-zinc-500">All {data.rows.length} pins</summary>
          <div className="mt-1 grid grid-cols-[auto_1fr_auto] gap-x-3 font-mono">
            {data.rows.map((r) => [<span key={r.pin + "n"} className={r.pads ? "" : "text-red-600"}>{r.pin}</span>, <span key={r.pin + "m"} className="truncate">{r.name}</span>, <span key={r.pin + "c"} className="text-zinc-500">{r.pads ? `${r.pads} pad${r.pads > 1 ? "s" : ""}` : "—"}</span>])}
          </div>
        </details>
        <ErrorBox error={apply.error} />
        {Object.keys(renames).length > 0 && (
          <Button size="sm" disabled={dirty || apply.isPending} onClick={() => apply.mutate()}>
            Renumber {Object.entries(renames).map(([a, b]) => `${a}→${b}`).join(", ")}
          </Button>
        )}
        {dirty && <div className="text-xs text-amber-600">Save or discard field edits first.</div>}
      </div>
    </Card>
  );
}

function DistiPanel({ p, dirty, onDone }: { p: Part; dirty: boolean; onDone: () => void }) {
  const [on, setOn] = useState(false);
  const [pick, setPick] = useState<Record<string, string>>({});
  const qs = new URLSearchParams({ force: "true", ...pick }).toString();
  const { data, isFetching, error } = useQuery({
    queryKey: ["distipick", p.ipn, qs], enabled: on, placeholderData: (x) => x,
    queryFn: () => api.get<DPlan>(`/api/parts/${enc(p.ipn)}/distipick?${qs}`),
  });
  const apply = useMutation({
    mutationFn: () => api.post(`/api/parts/${enc(p.ipn)}/distipick`, {
      force: true, pick: Object.fromEntries(Object.entries(data!.providers).filter(([, r]) => r.choice).map(([k, r]) => [k, r.choice!.pn])) }),
    onSuccess: () => { setOn(false); setPick({}); onDone(); },
  });
  const has = p.fields.DigiKey_PN && p.fields.Mouser_PN;
  const need = data?.need ? Object.entries(data.need).map(([k, v]) => k === "tol" ? `±${+v * 100}%` : k === "volts" ? `≥${v}V` : k === "mw" ? `≥${v}mW` : String(v)).join(" ") : "";
  return (
    <Card title="DigiKey & Mouser pick" actions={!on && <Button size="sm" variant={has ? "secondary" : "primary"} icon={<Wand2 className="size-3.5" />} onClick={() => setOn(true)}>{has ? "Compare" : "Auto-pick"}</Button>}>
      {!on ? (
        <div className="text-sm text-zinc-500">The equivalent part with the <b>most stock</b> at each distributor (same value, size and specs; cut tape from qty 1).</div>
      ) : isFetching && !data ? <Spinner label="Searching DigiKey & Mouser…" /> : (
        <div className="space-y-3 text-sm">
          <ErrorBox error={error || apply.error} />
          {data && <div className="text-xs text-zinc-500">{p.fields.Value} · {data.package}{need && ` · must meet ${need}`}{data.reason ? ` · ${data.reason}` : ""}</div>}
          {data && Object.entries(data.providers).map(([prov, r]) => (
            <div key={prov}>
              <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">{prov}</div>
              {r.error && <div className="text-xs text-red-600">{r.error}</div>}
              {!r.error && !r.candidates.length && <div className="text-xs text-zinc-500">{r.reason}</div>}
              <div className="space-y-1">
                {r.candidates.slice(0, 5).map((c) => (
                  <button key={c.pn} onClick={() => setPick({ ...pick, [prov]: c.pn })}
                    className={cx("block w-full rounded-lg border p-2 text-left", r.choice?.pn === c.pn ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 hover:border-zinc-400 dark:border-zinc-800")}>
                    <div className="flex justify-between gap-2"><span className="truncate font-mono text-xs">{c.mpn}</span><span className="text-xs">{c.stock.toLocaleString()} in stock</span></div>
                    <div className="flex justify-between text-xs text-zinc-500"><span className="truncate">{c.pn} · {c.manufacturer}</span>{c.price != null && <span>${c.price.toFixed(3)}</span>}</div>
                  </button>
                ))}
              </div>
            </div>
          ))}
          {data && Object.keys(data.fields).some((k) => k.startsWith("Alt")) && (
            <div className="text-xs text-zinc-500">Different manufacturer part than the MPN → also recorded as an approved alternate ({Object.entries(data.fields).filter(([k]) => k.endsWith("_MPN")).map(([, v]) => v).join(", ")}).</div>
          )}
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={!data || !Object.keys(data.fields).length || dirty} loading={apply.isPending}
              title={dirty ? "Save or revert your field edits first" : ""} onClick={() => apply.mutate()}>Use selected</Button>
            <Button size="sm" variant="ghost" onClick={() => { setOn(false); setPick({}); }}>Close</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

function LivePanel({ p, onApply, fill }: { p: Part; onApply: (f: Record<string, string>) => void; fill: React.ReactNode }) {
  const [on, setOn] = useState(false);
  const { data, isFetching, refetch, error } = useQuery({
    queryKey: ["live", p.ipn], enabled: on,
    queryFn: () => api.get<{ results: Record<string, SupplierPart>; errors: Record<string, string> }>(`/api/parts/${enc(p.ipn)}/live`),
  });
  return (
    <Card title="Suppliers" actions={<>{fill}<Button size="sm" icon={<RefreshCw className={cx("size-3.5", isFetching && "animate-spin")} />} onClick={() => (on ? refetch() : setOn(true))}>{on ? "Refresh" : "Check stock & price"}</Button></>}>
      {!on ? <div className="text-sm text-zinc-500">Live stock, pricing and lifecycle from LCSC, DigiKey and Mouser.</div> : isFetching && !data ? <Spinner /> : (
        <div className="space-y-3">
          <ErrorBox error={error} />
          {data && Object.entries(data.results).map(([prov, sp]) => (
            <div key={prov} className="rounded-lg border border-zinc-200 p-2.5 text-sm dark:border-zinc-800">
              <div className="flex items-center justify-between">
                <a href={sp.url} target="_blank" rel="noreferrer" className="font-medium capitalize text-emerald-700 hover:underline dark:text-emerald-400">{prov} <span className="font-mono text-xs text-zinc-500">{sp.pn}</span></a>
                <Badge tone={(sp.stock ?? 0) > 0 ? "emerald" : "red"}>{(sp.stock ?? 0).toLocaleString()} in stock</Badge>
              </div>
              <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-zinc-500">
                {sp.price_breaks.slice(0, 5).map((b) => <span key={b.qty}>{b.qty}+: ${b.price.toFixed(4)}</span>)}
              </div>
              {sp.lifecycle && <div className="mt-1 text-xs">Lifecycle: <span className={/obsolete|nrnd|last/i.test(sp.lifecycle) ? "text-red-500" : ""}>{sp.lifecycle}</span></div>}
              <div className="mt-1.5 flex gap-1.5">
                {prov === "digikey" && !p.fields.DigiKey_PN && <Button size="sm" onClick={() => onApply({ DigiKey_PN: sp.pn })}>Use DigiKey PN</Button>}
                {prov === "mouser" && !p.fields.Mouser_PN && <Button size="sm" onClick={() => onApply({ Mouser_PN: sp.pn })}>Use Mouser PN</Button>}
                {sp.lifecycle && sp.lifecycle !== p.fields.Lifecycle && <Button size="sm" onClick={() => onApply({ Lifecycle: sp.lifecycle })}>Set lifecycle</Button>}
                {sp.datasheet && !p.fields.Datasheet?.startsWith("http") && <Button size="sm" onClick={() => onApply({ Datasheet: sp.datasheet })}>Use datasheet</Button>}
              </div>
            </div>
          ))}
          {data && Object.entries(data.errors).map(([prov, e]) => <div key={prov} className="text-xs text-zinc-500"><span className="capitalize">{prov}</span>: {e}</div>)}
        </div>
      )}
    </Card>
  );
}

function FootprintPicker({ ipn, onDone, compact }: { ipn: string; onDone: () => void; compact?: boolean }) {
  const [open, setOpen] = useState(false);
  const sug = useQuery({ queryKey: ["fpsug", ipn], enabled: open, queryFn: () => api.get<BrowserItem[]>(`/api/parts/${enc(ipn)}/suggest/footprints`) });
  const set = useMutation({
    mutationFn: (it: BrowserItem) => api.put(`/api/parts/${enc(ipn)}/footprint`, it.source === "kpl" ? { source: "kpl", ref: it.ref } : { source: "stock", lib: it.lib, name: it.name }),
    onSuccess: () => { setOpen(false); onDone(); },
  });
  return (
    <>
      <Button size="sm" variant={compact ? "ghost" : "secondary"} icon={<Search className="size-3.5" />} onClick={() => setOpen(true)}>{compact ? "Change" : "Pick footprint"}</Button>
      {open && (sug.isLoading ? <div data-kpl-modal className="fixed inset-0 z-50 grid place-items-center bg-black/40"><Spinner label="Finding KiCad footprints that fit…" /></div> : (
        <KicadBrowser kind="footprint" ipn={ipn} title={`KiCad footprint for ${ipn}`} pickLabel="Use this footprint (copies it + 3D into the library)"
          suggestions={sug.data} busy={set.isPending} error={set.error} onClose={() => setOpen(false)} onPick={(it) => set.mutate(it)} />
      ))}
    </>
  );
}

/** Attach a 3D model file, e.g. the manufacturer's STEP. It starts centered on the pads; adjust placement fine-tunes it. */
function UploadModel({ ipn, onDone, link }: { ipn: string; onDone: () => void; link?: boolean }) {
  const [note, setNote] = useState("");
  const up = useMutation({
    mutationFn: async (f: File) => {
      const r = await fetch(`/api/parts/${enc(ipn)}/model/upload?filename=${enc(f.name)}`, { method: "POST", body: f });
      if (!r.ok) throw new ApiError(r.status, (await r.json().catch(() => ({}))).detail ?? r.statusText);
      return r.json();
    },
    onSuccess: (d: any) => { setNote(d.model_note ?? ""); onDone(); },
  });
  const pick = () => {
    const i = document.createElement("input");
    i.type = "file";
    i.accept = ".step,.stp,.wrl";
    i.onchange = () => i.files?.[0] && up.mutate(i.files[0]);
    i.click();
  };
  return (
    <>
      {link ? <button className="text-emerald-600 hover:underline" disabled={up.isPending} onClick={pick}>{up.isPending ? "uploading…" : "replace…"}</button>
        : <Button size="sm" icon={<Upload className="size-3.5" />} loading={up.isPending} onClick={pick}>Upload STEP file…</Button>}
      {up.error && <ErrorBox error={up.error} />}
      {note && !link && <span className="text-xs text-zinc-500">{note}</span>}
    </>
  );
}

function ModelAdjust({ p, onDone }: { p: Part; onDone: () => void }) {
  const m = p.models[0];
  const [open, setOpen] = useState(false);
  const [off, setOff] = useState(m.offset.map(String));
  const [rot, setRot] = useState(m.rotate.map(String));
  const [step, setStep] = useState("0.5");
  useEffect(() => { setOff(m.offset.map(String)); setRot(m.rotate.map(String)); }, [m.offset.join(), m.rotate.join()]);
  const save = useMutation({
    mutationFn: (v?: { offset: number[]; rotate: number[] }) => api.post(`/api/parts/${enc(p.ipn)}/model`,
      { source: "adjust", ...(v ?? { offset: off.map(Number), rotate: rot.map(Number) }) }),
    onSuccess: () => { onDone(); },
  });
  const r4 = (v: number) => Math.round(v * 10000) / 10000;
  /** move along an axis (0 x, 1 y, 2 z) or turn about z, and apply right away */
  const nudge = (axis: number, dir: 1 | -1) => {
    const o = off.map(Number), r = rot.map(Number);
    o[axis] = r4(o[axis] + dir * Number(step));
    save.mutate({ offset: o, rotate: r });
  };
  const turn = (deg: number) => {
    const r = rot.map(Number);
    r[2] = ((r[2] + deg) % 360 + 360) % 360;
    save.mutate({ offset: off.map(Number), rotate: r });
  };
  const NB = ({ label, title, onClick }: { label: string; title: string; onClick: () => void }) => (
    <button title={title} disabled={save.isPending} onClick={onClick}
      className="h-7 min-w-7 rounded border border-zinc-300 px-1.5 hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-800">{label}</button>
  );
  const remove = useMutation({ mutationFn: () => api.post(`/api/parts/${enc(p.ipn)}/model`, { source: "remove" }), onSuccess: onDone });
  return (
    <div className="mt-2 text-xs">
      <div className="flex items-center justify-between gap-2 text-zinc-500">
        <span className="min-w-0 truncate font-mono" title={m.path}>{m.file}</span>
        <span className="flex shrink-0 items-center gap-3">
          <button className="text-emerald-600 hover:underline" onClick={() => setOpen(!open)}>{open ? "close" : "adjust placement"}</button>
          <UploadModel ipn={p.ipn} onDone={onDone} link />
          <button className="text-zinc-500 hover:text-red-500 hover:underline" disabled={remove.isPending}
            onClick={() => confirm(`Remove the 3D model from ${p.footprint_ref}? The model file stays in the library.`) && remove.mutate()}>remove</button>
        </span>
      </div>
      <ErrorBox error={remove.error} />
      {open && (
        <div className="mt-2 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1">
            <span className="w-12 text-zinc-500">move</span>
            <NB label="←" title="Left (−X)" onClick={() => nudge(0, -1)} />
            <NB label="→" title="Right (+X)" onClick={() => nudge(0, 1)} />
            <NB label="↑" title="Up in top view (+Y)" onClick={() => nudge(1, 1)} />
            <NB label="↓" title="Down in top view (−Y)" onClick={() => nudge(1, -1)} />
            <NB label="Z+" title="Raise" onClick={() => nudge(2, 1)} />
            <NB label="Z−" title="Lower" onClick={() => nudge(2, -1)} />
            <select value={step} onChange={(e) => setStep(e.target.value)} title="Step"
              className="h-7 rounded border border-zinc-300 bg-transparent px-1 dark:border-zinc-700">
              {["0.05", "0.1", "0.5", "1", "1.27", "2.54"].map((v) => <option key={v} value={v}>{v} mm</option>)}
            </select>
            <span className="ml-2 text-zinc-500">turn</span>
            <NB label="⟲ 90°" title="Rotate counter-clockwise" onClick={() => turn(90)} />
            <NB label="⟳ 90°" title="Rotate clockwise" onClick={() => turn(-90)} />
            {save.isPending && <span className="text-zinc-400">re-rendering…</span>}
          </div>
          {(["offset", "rotate"] as const).map((kind) => (
            <div key={kind} className="flex items-center gap-1">
              <span className="w-12 text-zinc-500">{kind}</span>
              {[0, 1, 2].map((i) => (
                <Input key={i} type="number" step={kind === "offset" ? 0.05 : 90} className="h-7 text-xs"
                  value={(kind === "offset" ? off : rot)[i]}
                  onChange={(e) => { const a = [...(kind === "offset" ? off : rot)]; a[i] = e.target.value; (kind === "offset" ? setOff : setRot)(a); }} />
              ))}
            </div>
          ))}
          <Button size="sm" variant="primary" loading={save.isPending} onClick={() => save.mutate(undefined)}>Apply typed values</Button>
          <ErrorBox error={save.error} />
        </div>
      )}
    </div>
  );
}
