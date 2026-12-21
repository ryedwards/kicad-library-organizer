import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, CheckCircle2, ExternalLink, Library, Search, Sparkles, Star, X } from "lucide-react";
import { api, enc, urls } from "../api";
import { Badge, Button, Input, SevIcon, Spinner, SvgView, Tabs, cx } from "./ui";

export type BrowserItem = { lib: string; name: string; ref: string; description?: string; why?: string; source?: "stock" | "kpl" };
type Check = { ok: boolean; exact: boolean; missing_pads: string[]; unconnected_pads: string[] };
type Compare = { match: boolean; max_pos_err: number | null; max_size_err: number | null; reason?: string };

const SUGGESTED = "__suggested";
const ALL = "__all";
const KPL = "__kpl";

function useDebounced<T>(v: T, ms = 200) {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

/** KiCad-style library chooser (the "A" / footprint browser dialog) over KiCad's stock libraries. */
export function KicadBrowser({ kind, ipn, suggestions, initialQuery = "", title, pickLabel, onPick, onClose, busy, error }: {
  kind: "symbol" | "footprint"; ipn?: string; suggestions?: BrowserItem[]; initialQuery?: string; title?: string; pickLabel?: string;
  onPick: (item: BrowserItem) => void; onClose: () => void; busy?: boolean; error?: unknown;
}) {
  const [q, setQ] = useState(initialQuery);
  const dq = useDebounced(q.trim());
  const [lib, setLib] = useState<string>(suggestions?.length ? SUGGESTED : ALL);
  const [libFilter, setLibFilter] = useState("");
  const [sel, setSel] = useState<BrowserItem | null>(suggestions?.[0] ?? null);
  const listRef = useRef<HTMLDivElement>(null);

  const libs = useQuery({ queryKey: ["kl-libs", kind], staleTime: Infinity, queryFn: () => api.get<{ lib: string; count: number }[]>(`/api/kicad-lib/${kind}-libs`) });
  const items = useQuery({
    queryKey: ["kl-items", kind, lib, dq], enabled: lib !== SUGGESTED && (lib !== ALL || dq.length > 1),
    staleTime: 60_000,
    queryFn: async (): Promise<BrowserItem[]> => {
      if (lib === KPL) {
        const all = await api.get<{ ref: string; descr?: string }[]>("/api/footprints");
        const t = dq.toLowerCase().split(/\s+/).filter(Boolean);
        return all.filter((f) => t.every((x) => f.ref.toLowerCase().includes(x)))
          .map((f) => ({ lib: f.ref.split(":")[0], name: f.ref.split(":")[1], ref: f.ref, description: f.descr, source: "kpl" as const }));
      }
      const r = await api.get<BrowserItem[]>(`/api/kicad-lib/${kind}s?q=${enc(dq)}${lib !== ALL ? `&lib=${enc(lib)}` : ""}`);
      return r.map((x) => ({ ...x, source: "stock" as const }));
    },
  });
  const list: BrowserItem[] = lib === SUGGESTED ? (suggestions ?? []).map((s) => ({ ...s, source: s.source ?? "stock" })) : items.data ?? [];

  // keep a valid selection when the list changes
  useEffect(() => {
    if (list.length && (!sel || !list.some((x) => x.ref === sel.ref && x.source === sel.source))) setSel(list[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list.map((x) => x.ref).join()]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") return onClose();
    if (!list.length) return;
    const i = Math.max(0, list.findIndex((x) => x.ref === sel?.ref));
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const n = list[Math.min(list.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)))];
      setSel(n);
      listRef.current?.querySelector(`[data-ref="${CSS.escape(n.ref)}"]`)?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && sel && !busy) {
      e.preventDefault();
      onPick(sel);
    }
  };

  const shownLibs = useMemo(() => (libs.data ?? []).filter((l) => !libFilter || l.lib.toLowerCase().includes(libFilter.toLowerCase())), [libs.data, libFilter]);
  const noun = kind === "symbol" ? "symbol" : "footprint";

  return (
    <div data-kpl-modal className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={onClose}>
      <div className="flex h-[88vh] w-full max-w-[1400px] flex-col overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900"
        onMouseDown={(e) => e.stopPropagation()} onKeyDown={onKey}>
        <div className="flex items-center gap-3 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
          <Library className="size-5 text-emerald-600" />
          <div className="font-semibold">{title ?? `Choose a KiCad ${noun}`}</div>
          <div className="relative ml-4 max-w-xl flex-1">
            <Search className="absolute left-2.5 top-2.5 size-4 text-zinc-400" />
            <Input autoFocus value={q} placeholder={kind === "symbol" ? "Search name, description, keywords… (e.g. CAN transceiver SOIC)" : "Search… (e.g. SOIC-8 3.9x4.9, R 0402, QFN-32 5x5)"}
              onChange={(e) => { setQ(e.target.value); if (lib === SUGGESTED && e.target.value) setLib(ALL); }} className="pl-8" />
          </div>
          <span className="hidden text-xs text-zinc-500 lg:block">↑↓ select · Enter use · Esc close</span>
          <button onClick={onClose} className="ml-auto rounded p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"><X className="size-5" /></button>
        </div>
        <div className="grid min-h-0 flex-1 grid-cols-[230px_minmax(260px,1fr)_minmax(380px,1.3fr)]">
          {/* libraries */}
          <div className="flex min-h-0 flex-col border-r border-zinc-200 dark:border-zinc-800">
            <div className="p-2"><Input value={libFilter} onChange={(e) => setLibFilter(e.target.value)} placeholder="Filter libraries" className="h-8 text-xs" /></div>
            <div className="scroll-thin min-h-0 flex-1 overflow-auto px-1 pb-2 text-sm">
              {!!suggestions?.length && <LibRow active={lib === SUGGESTED} onClick={() => setLib(SUGGESTED)} icon={<Sparkles className="size-3.5 text-amber-500" />} label="Suggested" count={suggestions.length} />}
              <LibRow active={lib === ALL} onClick={() => setLib(ALL)} icon={<Search className="size-3.5" />} label="Search all libraries" />
              {kind === "footprint" && <LibRow active={lib === KPL} onClick={() => setLib(KPL)} icon={<Star className="size-3.5 text-emerald-500" />} label="Already in the library" />}
              <div className="my-1 border-t border-zinc-200 dark:border-zinc-800" />
              {libs.isLoading ? <Spinner /> : shownLibs.map((l) => (
                <LibRow key={l.lib} active={lib === l.lib} onClick={() => setLib(l.lib)} label={l.lib} count={l.count} />
              ))}
            </div>
          </div>
          {/* items */}
          <div ref={listRef} className="scroll-thin min-h-0 overflow-auto border-r border-zinc-200 dark:border-zinc-800">
            {lib === ALL && dq.length < 2 ? <div className="p-6 text-sm text-zinc-500">Type at least 2 characters, or pick a library on the left.</div>
              : items.isFetching && !list.length ? <Spinner /> : !list.length ? <div className="p-6 text-sm text-zinc-500">No matches.</div> : (
                <ul className="py-1">
                  {list.map((it) => (
                    <li key={it.source + it.ref}>
                      <button data-ref={it.ref} onClick={() => setSel(it)} onDoubleClick={() => !busy && onPick(it)}
                        className={cx("block w-full px-3 py-1.5 text-left", sel?.ref === it.ref && sel?.source === it.source ? "bg-emerald-100 dark:bg-emerald-900/40" : "hover:bg-zinc-100 dark:hover:bg-zinc-800/60")}>
                        <div className="flex items-center gap-1.5 truncate font-mono text-xs">
                          {lib !== it.lib && <span className="text-zinc-500">{it.lib}:</span>}<span className="font-medium">{it.name}</span>
                        </div>
                        {(it.why || it.description) && <div className="truncate text-[11px] text-zinc-500">{it.why ? <span className="text-amber-600">{it.why}</span> : it.description}</div>}
                      </button>
                    </li>
                  ))}
                  {list.length >= 400 && lib === ALL && <li className="px-3 py-2 text-xs text-zinc-500">Showing the first 400 - refine the search.</li>}
                </ul>
              )}
          </div>
          {/* preview */}
          <div className="scroll-thin min-h-0 overflow-auto p-4">
            {!sel ? <div className="text-sm text-zinc-500">Nothing selected.</div> : kind === "symbol"
              ? <SymbolPreview item={sel} ipn={ipn} /> : <FootprintPreview item={sel} ipn={ipn} />}
          </div>
        </div>
        <div className="flex items-center gap-3 border-t border-zinc-200 px-4 py-3 dark:border-zinc-800">
          <div className="min-w-0 flex-1 truncate font-mono text-sm">{sel ? `${sel.source === "kpl" ? "library: " : ""}${sel.ref}` : ""}</div>
          {error ? <span className="max-w-md truncate text-sm text-red-500">{String((error as Error).message ?? error)}</span> : null}
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon={<CheckCircle2 className="size-4" />} disabled={!sel} loading={busy} onClick={() => sel && onPick(sel)}>
            {pickLabel ?? `Use this ${noun}`}
          </Button>
        </div>
      </div>
    </div>
  );
}

function LibRow({ active, onClick, label, count, icon }: { active: boolean; onClick: () => void; label: string; count?: number; icon?: React.ReactNode }) {
  return (
    <button onClick={onClick}
      className={cx("flex w-full items-center gap-1.5 rounded-md px-2 py-1 text-left text-xs", active ? "bg-emerald-600 text-white" : "hover:bg-zinc-100 dark:hover:bg-zinc-800")}>
      {icon}<span className="min-w-0 flex-1 truncate">{label}</span>
      {count != null && <span className={cx("tabular-nums", active ? "text-emerald-100" : "text-zinc-400")}>{count}</span>}
    </button>
  );
}

function CheckLine({ check, what }: { check?: Check; what: "pads" | "pins" }) {
  if (!check) return null;
  if (check.exact) return <div className="flex items-center gap-1.5 text-sm text-emerald-600"><SevIcon s="ok" className="size-4" />Every pin has a pad, every pad has a pin</div>;
  return (
    <div className="space-y-0.5 text-sm">
      {check.missing_pads.length > 0 && <div className="flex items-start gap-1.5 text-red-600"><SevIcon s="error" className="mt-0.5 size-4 shrink-0" />Symbol pins with no pad: {check.missing_pads.join(", ")}</div>}
      {check.unconnected_pads.length > 0 && <div className="flex items-start gap-1.5 text-amber-600"><SevIcon s="warn" className="mt-0.5 size-4 shrink-0" />Pads with no {what === "pads" ? "symbol pin" : "pin"}: {check.unconnected_pads.join(", ")}</div>}
    </div>
  );
}

function SymbolPreview({ item, ipn }: { item: BrowserItem; ipn?: string }) {
  const d = useQuery({
    queryKey: ["kl-sym", item.ref, ipn], staleTime: Infinity,
    queryFn: () => api.get<any>(`/api/kicad-lib/symbol?lib=${enc(item.lib)}&name=${enc(item.name)}${ipn ? `&ipn=${enc(ipn)}` : ""}`),
  });
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-zinc-200 bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-950/40">
        <SvgView url={urls.stockSymbolSvg(item.lib, item.name)} className="h-80" />
      </div>
      {d.isLoading ? <Spinner /> : d.data && (
        <div className="space-y-2 text-sm">
          <div className="font-mono font-semibold">{d.data.ref}</div>
          {d.data.description && <div className="text-zinc-600 dark:text-zinc-300">{d.data.description}</div>}
          <div className="flex flex-wrap gap-1.5">
            <Badge>{d.data.pin_numbers.length} pins</Badge>{d.data.units > 1 && <Badge>{d.data.units} units</Badge>}
            {d.data.reference && <Badge>ref {d.data.reference}</Badge>}
            {d.data.datasheet?.startsWith("http") && <a href={d.data.datasheet} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-emerald-600 hover:underline"><BookOpen className="size-3" />Datasheet <ExternalLink className="size-3" /></a>}
          </div>
          {d.data.keywords && <div className="text-xs text-zinc-500">Keywords: {d.data.keywords}</div>}
          {d.data.fp_filters?.length > 0 && <div className="text-xs text-zinc-500">Footprint filters: <span className="font-mono">{d.data.fp_filters.join("  ")}</span></div>}
          {d.data.check && <div className="rounded-md border border-zinc-200 p-2 dark:border-zinc-800"><div className="mb-1 text-xs font-medium text-zinc-500">Against this part's footprint</div><CheckLine check={d.data.check} what="pads" /></div>}
        </div>
      )}
    </div>
  );
}

function FootprintPreview({ item, ipn }: { item: BrowserItem; ipn?: string }) {
  const [view, setView] = useState<"2d" | "iso" | "top">("2d");
  const kpl = item.source === "kpl";
  const d = useQuery({
    queryKey: ["kl-fp", item.ref, ipn], staleTime: Infinity, enabled: !kpl,
    queryFn: () => api.get<any>(`/api/kicad-lib/footprint?lib=${enc(item.lib)}&name=${enc(item.name)}${ipn ? `&ipn=${enc(ipn)}` : ""}`),
  });
  const cmp: Compare | undefined = d.data?.compare;
  return (
    <div className="space-y-3">
      <div className="flex justify-end"><Tabs value={view} onChange={setView} tabs={[{ id: "2d", label: "2D" }, { id: "iso", label: "3D iso" }, { id: "top", label: "3D top" }]} /></div>
      <div className="grid h-80 place-items-center rounded-lg border border-zinc-200 bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-950/40">
        {view === "2d" ? <SvgView url={kpl ? urls.footprintSvg(item.ref) : urls.stockFootprintSvg(item.lib, item.name)} className="h-80 w-full" />
          : <img key={item.ref + view} src={kpl ? urls.footprint3d(item.ref, view) : `/api/kicad-lib/footprint3d.png?lib=${enc(item.lib)}&name=${enc(item.name)}&side=${view}`} className="h-80 object-contain" alt="3D" />}
      </div>
      {kpl ? <div className="text-sm text-zinc-500">Footprint already in the library.</div> : d.isLoading ? <Spinner /> : d.data && (
        <div className="space-y-2 text-sm">
          <div className="font-mono font-semibold">{d.data.ref}</div>
          {d.data.description && <div className="text-zinc-600 dark:text-zinc-300">{d.data.description}</div>}
          <div className="flex flex-wrap gap-1.5">
            <Badge>{d.data.pad_numbers.length} pads</Badge><Badge>{d.data.smd ? "SMD" : "THT"}</Badge>
            <Badge tone={d.data.has_3d ? "emerald" : "red"}>{d.data.has_3d ? "3D model" : "no 3D model"}</Badge>
          </div>
          {d.data.tags && <div className="text-xs text-zinc-500">Tags: {d.data.tags}</div>}
          {(d.data.check || cmp) && (
            <div className="space-y-1 rounded-md border border-zinc-200 p-2 dark:border-zinc-800">
              <div className="text-xs font-medium text-zinc-500">Against this part</div>
              <CheckLine check={d.data.check} what="pins" />
              {cmp && (cmp.max_pos_err == null
                ? <div className="flex items-center gap-1.5 text-amber-600"><SevIcon s="warn" className="size-4" />Land pattern: {cmp.reason ?? "pads differ from current footprint"}</div>
                : <div className={cx("flex items-center gap-1.5", cmp.match ? "text-emerald-600" : "text-amber-600")}>
                  <SevIcon s={cmp.match ? "ok" : "warn"} className="size-4" />
                  Land pattern vs current: Δpos {cmp.max_pos_err} mm, Δsize {cmp.max_size_err} mm {cmp.match ? "(same)" : "(differs)"}
                </div>)}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
