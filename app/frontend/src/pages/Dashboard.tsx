import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Box, FileWarning, Footprints, PackageX, ShoppingCart, BookOpen, CheckCircle2, XCircle, PlusCircle, Inbox, Plug } from "lucide-react";
import { api, Part, Summary } from "../api";
import { Page } from "../App";
import { Badge, Card, ScoreRing, Spinner, Stat, cx } from "../components/ui";
import { SetupCard } from "../components/Setup";

const ISSUE_LABEL: Record<string, string> = {
  no_3d: "No 3D model", supplier_spec_mismatch: "Supplier part out of spec", supplier_other_mpn: "Supplier sells another MPN", "3d_missing_file": "3D file missing", "3d_external": "3D outside library", no_footprint: "No footprint",
  footprint_external: "Footprint not in library", footprint_missing: "Footprint file missing", pin_pad_mismatch: "Pin/pad mismatch",
  pad_unconnected: "Pads without pins", no_courtyard: "No courtyard", no_fab: "No fab layer", missing_mpn: "Missing MPN",
  missing_manufacturer: "Missing manufacturer", missing_description: "Missing description", missing_datasheet: "Missing datasheet",
  no_supplier: "No supplier PN", no_lcsc: "No LCSC (not JLC-assemblable)", lifecycle: "NRND / obsolete", ipn_format: "Bad IPN",
  missing_value: "Missing value", datasheet_not_url: "Datasheet not a URL", no_pins: "Symbol has no pins", ipn_field_mismatch: "IPN field mismatch",
};

export default function Dashboard() {
  const { data: s } = useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/api/summary") });
  const { data: parts } = useQuery({ queryKey: ["parts"], queryFn: () => api.get<Part[]>("/api/parts") });
  const { data: k } = useQuery({ queryKey: ["kicad"], queryFn: () => api.get<any>("/api/kicad/status") });
  if (!s) return <Spinner />;
  const h = s.health;
  const worst = (parts ?? []).filter((p) => p.score < 100).sort((a, b) => a.score - b.score).slice(0, 8);
  const missing = [
    { k: "footprint", label: "Footprint", icon: Footprints },
    { k: "3d", label: "3D model", icon: Box },
    { k: "datasheet", label: "Datasheet", icon: BookOpen },
    { k: "mpn", label: "MPN", icon: FileWarning },
    { k: "supplier", label: "Supplier PN", icon: ShoppingCart },
  ];
  const conn = k?.current;
  return (
    <Page title="Dashboard" subtitle={`Library at ${s.lib_dir}`}
      actions={<>
        <Link to="/import"><span className="inline-flex h-9 items-center gap-1.5 rounded-md border border-zinc-300 px-3.5 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"><Inbox className="size-4" />Import from designs</span></Link>
        <Link to="/new"><span className="inline-flex h-9 items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 text-sm font-medium text-white hover:bg-emerald-500"><PlusCircle className="size-4" />New part</span></Link>
      </>}>
      <SetupCard />
      <div className="grid gap-4 md:grid-cols-4">
        <div className="flex items-center gap-4 rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
          <ScoreRing score={h.score} size={72} />
          <div>
            <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Library health</div>
            <div className="mt-1 text-sm">{h.clean} clean · <span className="text-red-500">{h.with_errors} with errors</span></div>
          </div>
        </div>
        <Stat label="Atomic parts" value={h.parts} sub={`${s.generic_symbols} generic power symbols`} />
        <Stat label="Footprints / 3D models" value={`${s.footprints} / ${s.models}`} sub={`${s.footprint_libs.length} footprint libs`} />
        <div className="rounded-xl border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="text-xs font-medium uppercase tracking-wide text-zinc-500">Connections</div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Link to="/settings"><Badge tone={conn?.connected ? "emerald" : "amber"}><Plug className="size-3" />KiCad {s.kicad_version} {conn?.connected ? (conn.kpl_only ? "· library only" : "connected") : "not connected"}</Badge></Link>
            {Object.entries(s.suppliers).map(([n, ok]) => (
              <Badge key={n} tone={ok ? "emerald" : "zinc"}>{ok ? <CheckCircle2 className="size-3" /> : <XCircle className="size-3" />}{n}</Badge>
            ))}
          </div>
        </div>
      </div>

      <h2 className="mb-2 mt-6 text-sm font-semibold text-zinc-500">Missing items</h2>
      <div className="grid gap-3 sm:grid-cols-5">
        {missing.map((m) => {
          const n = h.missing[m.k] ?? 0;
          return (
            <Link key={m.k} to={`/parts?missing=${m.k}`}
              className={cx("flex items-center gap-3 rounded-xl border p-3 transition hover:shadow-sm",
                n ? "border-red-200 bg-red-50 dark:border-red-900/60 dark:bg-red-950/30" : "border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900")}>
              <m.icon className={cx("size-5", n ? "text-red-500" : "text-emerald-500")} />
              <div>
                <div className="text-lg font-semibold tabular-nums">{n}</div>
                <div className="text-xs text-zinc-500">without {m.label}</div>
              </div>
            </Link>
          );
        })}
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <Card title="Categories" className="lg:col-span-2">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
            {s.categories.map((c) => (
              <Link key={c.prefix} to={`/parts?cat=${c.prefix}`}
                className="flex items-center justify-between rounded-lg border border-zinc-200 px-3 py-2 text-sm hover:border-emerald-400 dark:border-zinc-800">
                <span><span className="font-mono text-xs text-zinc-500">{c.prefix}</span> {c.name}</span>
                <span className={cx("tabular-nums", c.count ? "font-semibold" : "text-zinc-400")}>{c.count}</span>
              </Link>
            ))}
          </div>
        </Card>
        <Card title="Needs attention">
          {worst.length === 0 ? (
            <div className="flex items-center gap-2 text-sm text-emerald-600"><CheckCircle2 className="size-4" /> Every part is clean.</div>
          ) : (
            <ul className="space-y-1.5">
              {worst.map((p) => (
                <li key={p.ipn}>
                  <Link to={`/parts/${p.ipn}`} className="flex items-center justify-between gap-2 rounded-md px-2 py-1 text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800">
                    <span className="truncate"><span className="font-mono text-xs">{p.ipn}</span> <span className="text-zinc-500">{p.fields.MPN || p.fields.Value}</span></span>
                    <Badge tone={p.score >= 70 ? "amber" : "red"}>{p.score}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          {Object.keys(h.issue_counts).length > 0 && (
            <div className="mt-4 border-t border-zinc-200 pt-3 dark:border-zinc-800">
              <div className="mb-1.5 text-xs font-medium text-zinc-500">Issue counts</div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(h.issue_counts).map(([c, n]) => <Badge key={c}>{ISSUE_LABEL[c] ?? c}: {n}</Badge>)}
              </div>
            </div>
          )}
        </Card>
      </div>
      {h.parts === 0 && (
        <div className="mt-6 rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-sm dark:border-emerald-900 dark:bg-emerald-950/30">
          <div className="font-semibold">Get started</div>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-zinc-600 dark:text-zinc-300">
            <li><Link className="text-emerald-700 underline dark:text-emerald-400" to="/import">Import Inbox</Link> - harvest the parts already used in your designs.</li>
            <li><Link className="text-emerald-700 underline dark:text-emerald-400" to="/passives">Passives</Link> - generate atomic resistors/capacitors (JLC Basic first).</li>
            <li><Link className="text-emerald-700 underline dark:text-emerald-400" to="/settings">KiCad & Settings</Link> - connect the library to KiCad (optionally with KiCad's own libraries switched off).</li>
          </ol>
        </div>
      )}
      <PackageX className="hidden" />
    </Page>
  );
}

export { ISSUE_LABEL };
