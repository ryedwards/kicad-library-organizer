import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Blocks, Plus } from "lucide-react";
import { api, enc } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, Empty, ErrorBox, Input, Select, Spinner, SvgView } from "../components/ui";

export default function BlocksPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["blocks"], queryFn: () => api.get<any[]>("/api/blocks") });
  const { data: projects } = useQuery({ queryKey: ["projects"], queryFn: () => api.get<any[]>("/api/projects") });
  const [proj, setProj] = useState("");
  const sheets = useQuery({ queryKey: ["sheets", proj], enabled: !!proj, queryFn: () => api.get<string[]>(`/api/projects/${enc(proj)}/sheets`) });
  const [sheet, setSheet] = useState("");
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const create = useMutation({
    mutationFn: () => api.post("/api/blocks", { sheet, name, description: desc }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["blocks"] }); qc.invalidateQueries({ queryKey: ["git"] }); setName(""); setDesc(""); },
  });
  return (
    <Page title="Design blocks" subtitle="Reusable circuit snippets (KiCad 10 design blocks): CAN transceiver + protection, buck converter, USB-C input…">
      <Card title="Create a block from a schematic sheet" className="mb-4">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={proj} onChange={(e) => { setProj(e.target.value); setSheet(""); }}>
            <option value="">Project…</option>{projects?.map((p) => <option key={p.dir}>{p.name}</option>)}
          </Select>
          <Select value={sheet} onChange={(e) => setSheet(e.target.value)} disabled={!proj}>
            <option value="">Sheet…</option>{sheets.data?.map((s) => <option key={s} value={s}>{s.split(/[\\/]/).pop()}</option>)}
          </Select>
          <Input placeholder="Block name (e.g. CAN_FD_Transceiver)" value={name} onChange={(e) => setName(e.target.value)} className="w-64" />
          <Input placeholder="Description" value={desc} onChange={(e) => setDesc(e.target.value)} className="w-80" />
          <Button variant="primary" icon={<Plus className="size-4" />} disabled={!sheet || !name} loading={create.isPending} onClick={() => create.mutate()}>Create</Button>
        </div>
        <p className="mt-2 text-xs text-zinc-500">Tip: put the circuit you want to reuse on its own hierarchical sheet. Blocks that still use symbols from outside the library are flagged below.</p>
        <ErrorBox error={create.error} />
      </Card>
      {isLoading ? <Spinner /> : !data?.length ? <Empty icon={<Blocks className="size-8" />} title="No design blocks yet" /> : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((b) => (
            <Card key={b.lib + b.name} title={b.name} actions={<Badge>{b.symbols} symbols</Badge>}>
              <SvgView url={`/api/blocks/${enc(b.lib)}/${enc(b.name)}.svg`} className="h-56" />
              <div className="mt-2 text-sm text-zinc-600 dark:text-zinc-400">{b.description}</div>
              {b.non_kpl.length > 0 && <div className="mt-2 text-xs text-amber-600">Symbols not in the library: {b.non_kpl.join(", ")}</div>}
            </Card>
          ))}
        </div>
      )}
    </Page>
  );
}
