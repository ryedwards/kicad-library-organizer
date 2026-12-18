import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, ExternalLink, Wand2, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api, enc } from "../api";
import { Badge, Button, ErrorBox, Spinner, cx } from "./ui";

type Row = { field: string; current: string; value: string; kind: "fill" | "replace" | "clear"; checked: boolean; why: string };
type Source = { pn: string; stock: number | null; url: string; lifecycle: string; sold: boolean };
type Candidate = { mpn: string; manufacturer: string; description: string; evidence: string[]; stock: number; sources: Record<string, Source>; fields: Row[] };
type FindResult = { candidates: Candidate[]; notes: string[]; errors: Record<string, string> };

const PROV: Record<string, string> = { lcsc: "LCSC", digikey: "DigiKey", mouser: "Mouser", easyeda: "LCSC" };

/** "Find & fill": look the part up by every clue it has, pick the right part if the clues disagree,
 *  review the proposed field values and apply them in one click. */
export function FindFill({ ipn, fields, onApply, saving, label = "Find & fill from suppliers", variant = "primary" }: {
  ipn: string; fields: Record<string, string>; onApply: (f: Record<string, string>) => void;
  saving?: boolean; label?: string; variant?: "primary" | "secondary";
}) {
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState<number | null>(null);
  const [sel, setSel] = useState<Record<string, boolean>>({});
  const find = useMutation({ mutationFn: () => api.post<FindResult>(`/api/parts/${enc(ipn)}/find`, { fields }) });
  const cands = find.data?.candidates ?? [];
  const cand = pick !== null ? cands[pick] : null;

  useEffect(() => { if (find.data?.candidates.length === 1) setPick(0); }, [find.data]);
  useEffect(() => { if (cand) setSel(Object.fromEntries(cand.fields.map((r) => [r.field, r.checked]))); }, [cand]);

  const start = () => { setOpen(true); setPick(null); find.mutate(); };
  const chosen = cand ? cand.fields.filter((r) => sel[r.field]) : [];
  const apply = () => { onApply(Object.fromEntries(chosen.map((r) => [r.field, r.value]))); setOpen(false); };

  return (
    <>
      <Button size="sm" variant={variant} icon={<Wand2 className="size-3.5" />} onClick={start}>{label}</Button>
      {open && (
        <div data-kpl-modal className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={() => setOpen(false)}>
          <div className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-900"
            onMouseDown={(e) => e.stopPropagation()}>
            <div className="flex items-center gap-3 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
              <Wand2 className="size-4 text-emerald-600" />
              <div className="flex-1 font-semibold">Find {ipn} at the suppliers</div>
              <button onClick={() => setOpen(false)} className="rounded p-1 hover:bg-zinc-100 dark:hover:bg-zinc-800"><X className="size-4" /></button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-4 text-sm">
              {find.isPending && <Spinner label="Looking it up at LCSC, DigiKey and Mouser…" />}
              <ErrorBox error={find.error} />
              {find.data && (
                <>
                  {find.data.notes.map((n) => <div key={n} className="rounded-md bg-amber-50 px-3 py-2 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">{n}</div>)}
                  {cands.length === 0 && find.data.notes.length === 0 && <div className="text-zinc-500">No supplier knows this part.</div>}
                  {cands.length > 1 && (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {cands.map((c, i) => (
                        <button key={c.mpn} onClick={() => setPick(i)}
                          className={cx("rounded-lg border p-3 text-left transition", pick === i ? "border-emerald-500 ring-2 ring-emerald-500/30" : "border-zinc-200 hover:border-zinc-400 dark:border-zinc-700")}>
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold">{c.mpn}</span>
                            {pick === i && <Check className="size-4 text-emerald-600" />}
                          </div>
                          <div className="text-xs text-zinc-500">{c.manufacturer}</div>
                          {c.description && <div className="mt-1 text-xs">{c.description}</div>}
                          <SourceBadges c={c} />
                          <div className="mt-1.5 text-xs text-zinc-500">From: {c.evidence.join(", ")}</div>
                        </button>
                      ))}
                    </div>
                  )}
                  {cands.length === 1 && cand && (
                    <div>
                      <span className="font-mono font-semibold">{cand.mpn}</span> <span className="text-zinc-500">{cand.manufacturer}</span>
                      <SourceBadges c={cand} />
                    </div>
                  )}
                  {cand && (cand.fields.length === 0 ? <div className="text-emerald-600">Fields already match the suppliers; nothing to change.</div> : (
                    <div>
                      <div className="mb-1.5 text-xs font-medium uppercase tracking-wide text-zinc-500">Changes for {cand.mpn}</div>
                      <div className="divide-y divide-zinc-100 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
                        {cand.fields.map((r) => (
                          <label key={r.field} className="flex cursor-pointer items-start gap-3 px-3 py-2 hover:bg-zinc-50 dark:hover:bg-zinc-800/50">
                            <input type="checkbox" className="mt-1" checked={!!sel[r.field]} onChange={(e) => setSel({ ...sel, [r.field]: e.target.checked })} />
                            <div className="w-28 shrink-0 pt-0.5 text-xs font-medium text-zinc-500">{r.field}</div>
                            <div className="min-w-0 flex-1">
                              {r.current && <div className="truncate text-xs text-zinc-500 line-through" title={r.current}>{r.current}</div>}
                              {r.kind === "clear" ? <div className="text-xs italic text-zinc-500">clear it</div> :
                                <div className="truncate" title={r.value}>{r.value}</div>}
                              {r.why && <div className="text-xs text-amber-600">{r.why}</div>}
                            </div>
                          </label>
                        ))}
                      </div>
                    </div>
                  ))}
                  {Object.entries(find.data.errors).map(([p, e]) => (
                    <div key={p} className="text-xs text-zinc-500">{PROV[p] ?? p} was skipped: {/rejected the API key|not configured/i.test(e)
                      ? <>its API key was rejected. <Link to="/settings" className="text-emerald-600 hover:underline">Settings</Link> shows why.</> : e}</div>
                  ))}
                </>
              )}
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-zinc-200 px-4 py-3 dark:border-zinc-800">
              {cands.length > 1 && !cand && <span className="mr-auto text-xs text-zinc-500">Pick the part above.</span>}
              <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
              <Button variant="primary" icon={<Check className="size-4" />} disabled={!chosen.length} loading={saving} onClick={apply}>
                Apply {chosen.length || ""} change{chosen.length === 1 ? "" : "s"} & save
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function SourceBadges({ c }: { c: Candidate }) {
  return (
    <div className="mt-1.5 flex flex-wrap gap-1">
      {Object.entries(c.sources).map(([p, s]) => (
        <a key={p} href={s.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
          <Badge tone={!s.sold ? "zinc" : (s.stock ?? 0) > 0 ? "emerald" : "red"}>
            {PROV[p] ?? p} {!s.sold ? "not sold" : `${(s.stock ?? 0).toLocaleString()} in stock`} <ExternalLink className="ml-0.5 inline size-3" />
          </Badge>
        </a>
      ))}
    </div>
  );
}
