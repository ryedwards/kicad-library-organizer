import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, Check, GitMerge, X } from "lucide-react";
import { api, enc, urls } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, ErrorBox, Spinner, SvgView, cx } from "../components/ui";

type Group = { ipns: string[]; reasons: string[]; strength: "strong" | "possible" };
type Check_ = { pins_without_pad: string[]; pads_without_pin: string[]; ok: boolean };
type Fp = { ref: string; exists: boolean; has_3d: boolean; courtyard: boolean; courtyard_ok: boolean; courtyard_fix: string | null; fab: boolean; used_by: string[]; also_used_by: string[]; checks: Record<string, Check_> };
type Field = { name: string; values: Record<string, string>; conflict: boolean; choice: string; evidence?: string; follows?: string };
type Plan = {
  ipns: string[]; keep: string; symbol: string; footprint: string; reasons: string[];
  parts: { ipn: string; lib: string; score: number; pins: number; footprint_ref: string; where_used: { project: string; refs: string[] }[]; issues: string[] }[];
  fields: Field[]; footprints: Fp[];
};

export default function Duplicates() {
  const [sp] = useSearchParams();
  const ipns = sp.get("ipns");
  return ipns ? <Resolve ipns={ipns.split(",")} /> : <List />;
}

function invalidate(qc: ReturnType<typeof useQueryClient>) {
  ["duplicates", "parts", "part", "summary", "git", "merge"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

function List() {
  const qc = useQueryClient();
  const { data, error } = useQuery({ queryKey: ["duplicates"], queryFn: () => api.get<{ groups: Group[]; retired: Record<string, { merged_into: string; date: string }> }>("/api/duplicates") });
  const distinct = useMutation({ mutationFn: (ipns: string[]) => api.post("/api/duplicates/distinct", { ipns }), onSuccess: () => invalidate(qc) });
  return (
    <Page title="Duplicates" subtitle="The same orderable part under more than one IPN. Merge them into one, or mark them as different parts.">
      <ErrorBox error={error || distinct.error} />
      {!data ? <Spinner /> : data.groups.length === 0 ? (
        <Card><div className="flex items-center gap-2 text-sm text-emerald-600"><Check className="size-4" /> No duplicates.</div></Card>
      ) : (
        <Card pad={false}>
          <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
            {data.groups.map((g) => (
              <li key={g.ipns.join()} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                <Badge tone={g.strength === "strong" ? "red" : "amber"}>{g.strength === "strong" ? "duplicate" : "possible"}</Badge>
                <span className="font-mono">{g.ipns.map((i, n) => <span key={i}>{n > 0 && " · "}<Link className="hover:underline" to={`/parts/${enc(i)}`}>{i}</Link></span>)}</span>
                <span className="flex-1 truncate text-xs text-zinc-500">{g.reasons.join("; ")}</span>
                <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} onClick={() => distinct.mutate(g.ipns)}>Different parts</Button>
                <Link to={`/duplicates?ipns=${g.ipns.map(enc).join(",")}`}><Button size="sm" variant="primary" icon={<GitMerge className="size-3.5" />}>Resolve</Button></Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {data && Object.keys(data.retired).length > 0 && (
        <div className="mt-4 text-xs text-zinc-500">Retired IPNs (never reused; designs that still use them re-link to the survivor): {Object.entries(data.retired).map(([k, v]) => `${k} → ${v.merged_into}`).join(", ")}</div>
      )}
    </Page>
  );
}

function Resolve({ ipns }: { ipns: string[] }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [keep, setKeep] = useState<string | null>(null);
  const { data: plan, error, isFetching } = useQuery({
    queryKey: ["merge", ipns.join(), keep], placeholderData: (x) => x,
    queryFn: () => api.get<Plan>(`/api/merge?ipns=${ipns.map(enc).join(",")}${keep ? `&keep=${enc(keep)}` : ""}`),
  });
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [symbol, setSymbol] = useState("");
  const [footprint, setFootprint] = useState("");
  const [addAlts, setAddAlts] = useState(true);
  const [removeOrphans, setRemoveOrphans] = useState(true);
  const [showSame, setShowSame] = useState(false);
  useEffect(() => {
    if (!plan) return;
    setChoices(Object.fromEntries(plan.fields.map((f) => [f.name, f.choice])));
    setSymbol(plan.symbol); setFootprint(plan.footprint);
  }, [plan]);
  const apply = useMutation({
    mutationFn: () => api.post<{ keep: string; removed: string[] }>("/api/merge", { ipns: plan!.ipns, keep: plan!.keep, choices, symbol, footprint, add_alts: addAlts, remove_orphans: removeOrphans }),
    onSuccess: (r) => { invalidate(qc); nav(`/parts/${enc(r.keep)}`); },
  });
  const fp = plan?.footprints.find((f) => f.ref === footprint);
  const check = fp && symbol ? fp.checks[symbol] : null;
  const fields = useMemo(() => plan?.fields.filter((f) => showSame || f.conflict) ?? [], [plan, showSame]);
  const conflicts = plan?.fields.filter((f) => f.conflict).length ?? 0;
  const drop = plan?.ipns.filter((i) => i !== plan.keep) ?? [];
  const cols = `minmax(9rem,auto) repeat(${plan?.ipns.length ?? 2}, minmax(0,1fr))`;

  if (!plan) return <Page title="Merge"><ErrorBox error={error} />{!error && <Spinner label="Comparing parts…" />}</Page>;
  return (
    <Page title={`Merge ${plan.ipns.join(" + ")}`} subtitle={plan.reasons.join("; ") || "Picked by hand (not flagged as duplicates)"}
      actions={<Link to="/duplicates"><Button size="sm" variant="ghost">All duplicates</Button></Link>}>
      <div className="space-y-4">
        <ErrorBox error={error || apply.error} />
        {new Set(plan.ipns.map((i) => i.split("-")[0])).size > 1 && (
          <div className="flex items-center gap-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
            <AlertTriangle className="size-4 shrink-0" /> These parts are in different categories ({[...new Set(plan.ipns.map((i) => i.split("-")[0]))].join(", ")}). Merging is almost always a mistake unless one was filed in the wrong category.
          </div>
        )}
        {/* survivor */}
        <Card title="1 · Which IPN survives">
          <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${plan.ipns.length}, minmax(0,1fr))` }}>
            {plan.parts.map((p) => (
              <button key={p.ipn} onClick={() => setKeep(p.ipn)}
                className={cx("rounded-lg border p-3 text-left text-sm", plan.keep === p.ipn ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 hover:border-zinc-400 dark:border-zinc-800")}>
                <div className="flex items-center justify-between"><span className="font-mono font-semibold">{p.ipn}</span>
                  {plan.keep === p.ipn ? <Badge tone="emerald">keeps</Badge> : <Badge tone="zinc">retired</Badge>}</div>
                <div className="mt-1 text-xs text-zinc-500">score {p.score} · {p.pins} pins · {p.where_used.length ? p.where_used.map((u) => `${u.project} (${u.refs.join(", ")})`).join("; ") : "not used in a design"}</div>
                {p.issues.length > 0 && <div className="mt-1 text-xs text-red-600">{p.issues.join("; ")}</div>}
              </button>
            ))}
          </div>
          <div className="mt-2 text-xs text-zinc-500">The retired IPN is deleted and recorded in the library repo's <span className="font-mono">merges.yaml</span>: it is never reused, and designs that still use it re-link to the survivor from Projects.</div>
          {isFetching && <Spinner label="Updating…" />}
        </Card>

        {/* symbol + footprint */}
        <Card title="2 · Symbol and footprint">
          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Symbol</div>
              <div className="grid grid-cols-2 gap-2">
                {plan.parts.map((p) => (
                  <button key={p.ipn} onClick={() => setSymbol(p.ipn)} className={cx("rounded-lg border p-1 text-left", symbol === p.ipn ? "border-emerald-500" : "border-zinc-200 opacity-70 hover:opacity-100 dark:border-zinc-800")}>
                    <SvgView url={urls.symbolSvg(p.ipn)} className="h-44" />
                    <div className="px-1 text-xs"><span className="font-mono">{p.ipn}</span> · {p.pins} pins</div>
                  </button>
                ))}
              </div>
            </div>
            <div>
              <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">Footprint</div>
              <div className="grid grid-cols-2 gap-2">
                {plan.footprints.map((f) => (
                  <button key={f.ref} onClick={() => setFootprint(f.ref)} className={cx("rounded-lg border p-1 text-left", footprint === f.ref ? "border-emerald-500" : "border-zinc-200 opacity-70 hover:opacity-100 dark:border-zinc-800")}>
                    {f.exists ? <SvgView url={urls.footprintSvg(f.ref)} className="h-44" /> : <div className="grid h-44 place-items-center text-xs text-red-600">file missing</div>}
                    <div className="truncate px-1 text-xs font-mono" title={f.ref}>{f.ref.split(":")[1]}</div>
                    <div className="flex flex-wrap gap-1 px-1 pb-1 pt-0.5">
                      <Badge tone={f.has_3d ? "emerald" : "red"}>{f.has_3d ? "3D" : "no 3D"}</Badge>
                      <Badge tone={f.courtyard && f.courtyard_ok ? "emerald" : "amber"}
                        title={f.courtyard_fix ? `Merging fixes it: ${f.courtyard_fix}` : undefined}>
                        {f.courtyard && f.courtyard_ok ? "courtyard" : `${f.courtyard ? "courtyard too small" : "no courtyard"}${f.courtyard_fix ? ` → ${f.courtyard_fix}` : ""}`}</Badge>
                      {f.also_used_by.length > 0 && <Badge tone="sky" title={f.also_used_by.join(", ")}>+{f.also_used_by.length} other parts</Badge>}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
          {check && (
            <div className={cx("mt-3 flex items-start gap-2 rounded-lg p-2 text-sm", check.ok ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-400" : "bg-red-50 text-red-700 dark:bg-red-950/30 dark:text-red-400")}>
              {check.ok ? <Check className="mt-0.5 size-4 shrink-0" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0" />}
              <div>
                {check.ok ? `Every pin of ${symbol}'s symbol has a pad on this footprint.` : `${symbol}'s symbol pins with no pad here: ${check.pins_without_pad.join(", ")}. Pick the other symbol or footprint, or fix with the pin map after merging.`}
                {check.ok && check.pads_without_pin.length > 0 && <span className="text-zinc-500"> Pads with no pin: {check.pads_without_pin.join(", ")}.</span>}
              </div>
            </div>
          )}
        </Card>

        {/* fields */}
        <Card title={`3 · Fields (${conflicts} conflict${conflicts === 1 ? "" : "s"})`}
          actions={<label className="flex items-center gap-1.5 text-xs text-zinc-500"><input type="checkbox" checked={showSame} onChange={(e) => setShowSame(e.target.checked)} /> show matching fields</label>}>
          <div className="grid gap-x-3 gap-y-1 text-sm" style={{ gridTemplateColumns: cols }}>
            <div />
            {plan.ipns.map((i) => <div key={i} className="pb-1 font-mono text-xs font-semibold text-zinc-500">{i}</div>)}
            {fields.map((f) => [
              <div key={f.name} className="py-1 text-xs text-zinc-500">
                {f.name}
                {f.evidence && <div className="text-emerald-600">{f.evidence}</div>}
                {f.follows && <div className="text-zinc-400">follows {f.follows}</div>}
              </div>,
              ...plan.ipns.map((i) => {
                const v = f.values[i] ?? "";
                const on = choices[f.name] === i;
                return (
                  <button key={f.name + i} disabled={!f.conflict} onClick={() => setChoices({ ...choices, [f.name]: i })}
                    className={cx("min-w-0 break-words rounded-md border px-2 py-1 text-left text-xs",
                      !f.conflict ? "border-transparent text-zinc-500" : on ? "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/30" : "border-zinc-200 text-zinc-500 line-through decoration-zinc-400 hover:border-zinc-400 dark:border-zinc-800")}>
                    {v || <span className="italic text-zinc-400">empty</span>}
                  </button>
                );
              }),
            ])}
          </div>
          <div className="mt-3 space-y-1 text-xs">
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={addAlts} onChange={(e) => setAddAlts(e.target.checked)} /> Keep the losing MPN(s) as approved alternates (Alt<i>N</i>_MPN)</label>
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={removeOrphans} onChange={(e) => setRemoveOrphans(e.target.checked)} /> Delete footprints and 3D models no part uses after the merge</label>
          </div>
        </Card>

        <div className="flex items-center justify-end gap-3">
          {check && !check.ok && <span className="text-xs text-red-600">Pins won't all connect with this symbol/footprint pair.</span>}
          <Button variant="primary" icon={<GitMerge className="size-4" />} loading={apply.isPending} disabled={apply.isPending || !symbol || !footprint}
            onClick={() => apply.mutate()}>Merge into {plan.keep} · retire {drop.join(", ")}</Button>
        </div>
      </div>
    </Page>
  );
}
