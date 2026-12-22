import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { GitCommit, Download, Upload, GitPullRequest, UserPlus, GitBranch, CloudUpload, ExternalLink } from "lucide-react";
import { api, enc, urls } from "../api";
import { Page } from "../App";
import { Badge, Button, Card, ErrorBox, Input, Spinner, SvgView } from "../components/ui";

export default function GitPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["git"], queryFn: () => api.get<any>("/api/git/status") });
  const prs = useQuery({ queryKey: ["prs"], queryFn: () => api.get<any[]>("/api/git/prs"), enabled: !!data?.info?.remote });
  const inval = () => ["git", "prs", "parts", "summary"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const [msg, setMsg] = useState("");
  const [branch, setBranch] = useState("");
  const [prTitle, setPrTitle] = useState("");
  const [friend, setFriend] = useState("");
  const [repoName, setRepoName] = useState("");
  useEffect(() => { if (data?.info?.name && !repoName) setRepoName(data.info.name); }, [data?.info?.name]);
  const commit = useMutation({ mutationFn: () => api.post("/api/git/commit", { message: msg }), onSuccess: () => { setMsg(""); inval(); } });
  const pull = useMutation({ mutationFn: () => api.post<any>("/api/git/pull"), onSuccess: inval });
  const push = useMutation({ mutationFn: () => api.post<any>("/api/git/push"), onSuccess: inval });
  const mkBranch = useMutation({ mutationFn: () => api.post("/api/git/branch", { name: branch, create: true }), onSuccess: () => { setBranch(""); inval(); } });
  const pr = useMutation({ mutationFn: () => api.post<any>("/api/git/prs", { title: prTitle }), onSuccess: inval });
  const invite = useMutation({ mutationFn: () => api.post<any>("/api/git/invite", { username: friend }) });
  const remote = useMutation({ mutationFn: () => api.post<any>("/api/git/remote", { name: repoName, private: true }), onSuccess: inval });
  const checkout = useMutation({ mutationFn: (n: number) => api.post(`/api/git/prs/${n}/checkout`), onSuccess: inval });

  if (isLoading || !data) return <Spinner />;
  const info = data.info;
  const autoMsg = () => {
    const a = data.parts.filter((p: any) => p.change === "added").map((p: any) => p.ipn);
    const m = data.parts.filter((p: any) => p.change === "modified").map((p: any) => p.ipn);
    const r = data.parts.filter((p: any) => p.change === "removed").map((p: any) => p.ipn);
    return [a.length && `Add ${a.join(", ")}`, m.length && `Update ${m.join(", ")}`, r.length && `Remove ${r.join(", ")}`].filter(Boolean).join("; ").slice(0, 200) || "Library update";
  };
  return (
    <Page title="Git & sharing" subtitle={info.remote || "No GitHub remote yet"}
      actions={info.remote && <>
        <Badge>⎇ {info.branch}</Badge>
        {info.ahead > 0 && <Badge tone="amber">{info.ahead} to push</Badge>}
        {info.behind > 0 && <Badge tone="sky">{info.behind} to pull</Badge>}
        <Button icon={<Download className="size-4" />} loading={pull.isPending} onClick={() => pull.mutate()}>Pull</Button>
        <Button icon={<Upload className="size-4" />} loading={push.isPending} onClick={() => push.mutate()}>Push</Button>
      </>}>
      <ErrorBox error={pull.error || push.error} />
      {!info.remote && (
        <Card title="Publish to GitHub (private)" className="mb-4">
          <div className="flex items-center gap-2">
            <Input value={repoName} onChange={(e) => setRepoName(e.target.value)} className="w-72" />
            <Button variant="primary" icon={<CloudUpload className="size-4" />} loading={remote.isPending} disabled={!info.has_commits}
              onClick={() => confirm(`Create private GitHub repo '${repoName}' under ${info.gh_user || "your account"} and push?`) && remote.mutate()}>Create private repo & push</Button>
            {!info.has_commits && <span className="text-xs text-zinc-500">Make a first commit below.</span>}
          </div>
          <ErrorBox error={remote.error} />
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={`Changes (${data.files.length} files)`} className="lg:col-span-2">
          {data.parts.length > 0 && (
            <div className="mb-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {data.parts.slice(0, 24).map((p: any) => <PartChange key={p.ipn} p={p} />)}
            </div>
          )}
          <div className="scroll-thin max-h-56 overflow-auto font-mono text-xs">
            {data.files.map((f: any) => (
              <div key={f.path} className="flex gap-2"><span className="w-6 text-amber-600">{f.status}</span><span className="truncate">{f.path}</span></div>
            ))}
            {!data.files.length && <div className="font-sans text-sm text-zinc-500">Working tree clean.</div>}
          </div>
          {data.files.length > 0 && (
            <div className="mt-3 flex gap-2">
              <Input placeholder="Commit message" value={msg} onChange={(e) => setMsg(e.target.value)} onFocus={() => !msg && setMsg(autoMsg())} />
              <Button variant="primary" icon={<GitCommit className="size-4" />} disabled={!msg.trim()} loading={commit.isPending} onClick={() => commit.mutate()}>Commit all</Button>
            </div>
          )}
          <ErrorBox error={commit.error} />
        </Card>
        <div className="space-y-4">
          <Card title="Branch & pull request">
            <div className="flex gap-2">
              <Input placeholder="new-branch-name" value={branch} onChange={(e) => setBranch(e.target.value)} />
              <Button icon={<GitBranch className="size-4" />} disabled={!branch} loading={mkBranch.isPending} onClick={() => mkBranch.mutate()}>Create</Button>
            </div>
            {info.remote && info.branch !== "main" && (
              <div className="mt-3 flex gap-2">
                <Input placeholder="PR title" value={prTitle} onChange={(e) => setPrTitle(e.target.value)} />
                <Button variant="primary" icon={<GitPullRequest className="size-4" />} disabled={!prTitle} loading={pr.isPending} onClick={() => pr.mutate()}>Open PR</Button>
              </div>
            )}
            {pr.data && <a className="mt-2 block text-sm text-emerald-600 underline" href={pr.data.url} target="_blank" rel="noreferrer">{pr.data.url}</a>}
            <ErrorBox error={mkBranch.error || pr.error} />
          </Card>
          <Card title="Share with a friend">
            <p className="mb-2 text-xs text-zinc-500">Invites a GitHub user as a collaborator on this library repo. They install KiLO, choose <b>Clone my team's library</b>, click <b>Connect KiCad</b>, and send changes back as pull requests.</p>
            <div className="flex gap-2">
              <Input placeholder="GitHub username" value={friend} onChange={(e) => setFriend(e.target.value)} />
              <Button icon={<UserPlus className="size-4" />} disabled={!friend || !info.remote} loading={invite.isPending} onClick={() => invite.mutate()}>Invite</Button>
            </div>
            {invite.data && <div className="mt-2 text-sm text-emerald-600">{invite.data.result}</div>}
            <ErrorBox error={invite.error} />
          </Card>
        </div>
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Open pull requests">
          {!info.remote ? <div className="text-sm text-zinc-500">No remote.</div> : prs.isLoading ? <Spinner /> : !prs.data?.length ? <div className="text-sm text-zinc-500">None.</div> : (
            <ul className="space-y-2">
              {prs.data.map((p: any) => (
                <li key={p.number} className="flex items-center justify-between gap-2 text-sm">
                  <a href={p.url} target="_blank" rel="noreferrer" className="truncate hover:underline">#{p.number} {p.title} <span className="text-xs text-zinc-500">by {p.author?.login} · {p.headRefName}</span> <ExternalLink className="inline size-3" /></a>
                  <Button size="sm" loading={checkout.isPending} onClick={() => checkout.mutate(p.number)}>Check out & review</Button>
                </li>
              ))}
            </ul>
          )}
          <ErrorBox error={prs.error || checkout.error} />
        </Card>
        <Card title="Recent commits">
          <ul className="space-y-1 text-xs">
            {data.log.map((c: any) => <li key={c.hash} className="truncate"><span className="font-mono text-emerald-600">{c.hash}</span> {c.subject} <span className="text-zinc-500">· {c.author}, {c.when}</span></li>)}
          </ul>
        </Card>
      </div>
    </Page>
  );
}

function PartChange({ p }: { p: any }) {
  const [show, setShow] = useState(false);
  const old = useQuery({ queryKey: ["olddiff", p.ipn], enabled: show && p.change === "modified", queryFn: () => api.get<any>(`/api/git/part-diff/${enc(p.ipn)}?lib=${enc(p.lib)}`) });
  const tone = p.change === "added" ? "emerald" : p.change === "removed" ? "red" : "amber";
  return (
    <div className="rounded-lg border border-zinc-200 p-2 dark:border-zinc-800">
      <div className="flex items-center justify-between">
        {p.change === "removed" ? <span className="font-mono text-xs">{p.ipn}</span> : <Link to={`/parts/${p.ipn}`} className="font-mono text-xs hover:underline">{p.ipn}</Link>}
        <div className="flex items-center gap-1"><Badge tone={tone as any}>{p.change}</Badge>
          {p.change === "modified" && <button className="text-[10px] text-emerald-600 hover:underline" onClick={() => setShow(!show)}>{show ? "hide" : "compare"}</button>}</div>
      </div>
      {show && p.change === "modified" && (
        <div className="mt-1 grid grid-cols-2 gap-1">
          <div><div className="text-[10px] text-zinc-500">before</div>{old.data?.old_svg ? <div className="kicad-svg h-24 p-1" dangerouslySetInnerHTML={{ __html: old.data.old_svg.replace(/<\?xml[^>]*>/, "") }} /> : <Spinner />}</div>
          <div><div className="text-[10px] text-zinc-500">after</div><SvgView url={urls.symbolSvg(p.ipn)} className="h-24" /></div>
        </div>
      )}
    </div>
  );
}
