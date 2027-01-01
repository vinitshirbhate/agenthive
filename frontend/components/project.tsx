"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, ArrowUpRight, Check, CircleStop, Download, FileCode2, GitCommitHorizontal,
  Inbox, ListChecks, Pause, Play, Send, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Field, FieldLabel } from "@/components/ui/field";
import { active, api, BuildTask, Decision, LogEvent, post, Project, response, roles, statuses, supabase, VerificationReport, WebPlan } from "@/lib/hive";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorNotice, EvidenceSheet, Status } from "./feedback";

import { EventEvidence, eventSummary, Facts, Technical, Workflow } from "./swarm";

const channels = {team:"Team",builds:"Builds",checks:"Checks"};
type CodexState = "disconnected" | "configured" | "connecting" | "unavailable" | "failed";
const eventNames:Record<string,string> = {
  "project.created":"Draft created", "plan.prepared":"Plan prepared", "recruitment.started":"Recruitment started",
  "decision.recorded":"Candidate comparison recorded", "agent.invited":"Invitation sent", "agent.joined":"Agent joined",
  "agent.declined":"Invitation declined", "project.running":"Team started", "artifact.submitted":"Artifact submitted",
  "verification.started":"Independent verification started", "check.passed":"Independent verification passed",
  "check.failed":"Independent verification found a failure", "trust.updated":"Reputation updated",
  "project.delivered":"Verified revision delivered", "project.blocked":"Project needs attention", "project.stopped":"Project stopped",
  "task.started":"Task started", "repair.started":"Replacement started with retained artifacts",
  "project.paused":"Project paused", "message.sent":"Message",
  "web_build.provisioning":"Preparing coding sandbox", "web_build.building":"Codex is building", "web_build.checking":"Checking app startup",
  "web_build.startup_checked":"Startup check passed", "web_build.functional_checked":"Approved functional checks passed",
  "web_build.restored":"Saved source restored",
  "web_build.failed":"Local build failed",
  "web_build.queued":"Build queued", "web_build.cleaning":"Cleaning up build sandboxes",
  "web_build.cancelling":"Cancellation requested", "web_build.cancelled":"Build cancelled",
  "web_build.recruiting":"Recruiting marketplace agents", "web_build.task_running":"Agent started task",
  "web_build.task_submitted":"Agent submitted handoff", "web_build.task_failed":"Agent task failed"
};
const feature:Record<string,string> = {relevance:"Relevance",proficiency:"Proficiency",reputation:"Reputation",
  compatibility:"Compatibility",collaboration:"Collaboration",capacity:"Capacity"};

function CompareView({decision}:{decision:Decision}) {
  const winner = decision.candidates.find(row=>row.id===decision.winner_id);
  const runner = decision.candidates.find(row=>row.id===decision.runner_up_id);
  return <div className="evidence-stack">
    <p>{decision.policy_version} · {decision.candidates.length} candidates</p>
    {winner ? <h3>{winner.name} ranked first{runner ? ` by ${((winner.score ?? 0)-(runner.score ?? 0)).toFixed(2)} points` : ""}</h3> :
      <h3>No eligible candidate</h3>}
    {runner && <section><h3>Compared with {runner.name}</h3><dl className="facts">
      {Object.entries(decision.weighted_differences).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1])).map(([key,delta])=>
        <div key={key}><dt>{feature[key]}</dt><dd>{delta>0?"+":""}{delta.toFixed(2)}</dd></div>)}
    </dl></section>}
    {decision.candidates.map(candidate=><section className="panel padded" key={candidate.id}>
      <div className="spread"><Link className="text-link" href={`/agents/${candidate.agent_id}`}>{candidate.name}<ArrowUpRight size={13}/></Link>
        <Badge variant="outline">{candidate.score?.toFixed(2) ?? "Ineligible"}</Badge></div>
      {candidate.exclusions.length ? <ul className="plain-list">{candidate.exclusions.map(value=><li key={value}>{value}</li>)}</ul> :
        <><p>{candidate.matched.join(" · ")}</p><p>{candidate.outcome_count} scored outcomes</p>
          <details><summary>Score breakdown</summary><dl className="facts">{Object.entries(candidate.parts ?? {}).map(([key,value])=>
            <div key={key}><dt>{feature[key]}</dt><dd>{value.toFixed(2)}</dd></div>)}</dl></details></>}
      <Technical value={{evidence_id:candidate.evidence_id}}/>
    </section>)}
  </div>;
}

export function ProjectView({id,section,token}:{id:string;section:string;token:string}) {
  const router = useRouter();
  const path = `/projects/${id}`;
  const [project,setProject] = useState<Project>();
  const [events,setEvents] = useState<LogEvent[]>([]);
  const [pane,setPane] = useState("plan");
  const [channel,setChannel] = useState("all");
  const [error,setError] = useState("");
  const [offline,setOffline] = useState(false);
  const [busy,setBusy] = useState(false);
  const [codex,setCodex] = useState<CodexState>();
  const [drawer,setDrawer] = useState<{title:string;body:ReactNode}>();
  const [viewed,setViewed] = useState(0);
  const opener = useRef<HTMLElement|null>(null);
  const feed = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const lastSeq = useRef(0);
  const refreshing = useRef(false);
  const refresh = useCallback(async () => {
    if (refreshing.current) return;
    refreshing.current = true;
    try {
      const upcoming = await api<Project>(path,token);
      const collected:LogEvent[] = [];
      let cursor=lastSeq.current;
      while (cursor < upcoming.last_sequence || cursor === 0) {
        const batch = await api<LogEvent[]>(`${path}/events?after=${cursor}`,token);
        if (!batch.length) break;
        collected.push(...batch);
        cursor = batch[batch.length-1].seq;
      }
      lastSeq.current=cursor;
      setProject(upcoming);
      if (collected.length) setEvents(old=>[...old,...collected]);
      setOffline(false);
    } catch {
      setOffline(true);
    } finally {refreshing.current=false;}
  },[path,token]);
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(()=>void refresh(),1400);
    const realtime = supabase?.channel(`project-${id}`).on("postgres_changes",{
      event:"INSERT",schema:"public",table:"events",filter:`project_id=eq.${id}`
    },()=>void refresh()).subscribe();
    return ()=>{window.clearInterval(timer);if (realtime) void supabase?.removeChannel(realtime);};
  },[id,refresh]);
  useEffect(()=>{
    if (section==="team" && new URLSearchParams(window.location.search).get("follow")==="1"
      && ["running","verifying","delivered"].includes(project?.status ?? "")) {
      router.replace(`${path}/workspace`);
    }
  },[path,project?.status,router,section]);
  function show(title:string,body:ReactNode,source?:HTMLElement) {
    if (!drawer) opener.current = source ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    setDrawer({title,body});
  }
  function close() {
    setDrawer(undefined);
    requestAnimationFrame(()=>opener.current?.focus());
  }
  useEffect(()=>{
    if (codex!=="connecting") return;
    let active=true;
    let timer:number;
    const poll=async ()=>{
      try {
        const status=await api<{codex:CodexState}>("/ai/connections",token);
        if (!active) return;
        if (status.codex==="connecting") timer=window.setTimeout(poll,1800);
        else setCodex(status.codex);
      } catch {
        if (active) setCodex("unavailable");
      }
    };
    timer=window.setTimeout(poll,1800);
    return ()=>{active=false;window.clearTimeout(timer);};
  },[codex,token]);

  async function connectCodex() {
    setError("");
    try {
      const status=await api<{codex:CodexState}>("/ai/connections/openai/connect",token,post());
      setCodex(status.codex);
    } catch (error) {setError((error as Error).message);}
  }

  async function command(name:string,body:unknown={},destination?:string) {
    if (busy) return false;
    setBusy(true);setError("");
    try {
      if (name==="web-build" || (project?.local_codex_planning && ["web-plan","web-source","start"].includes(name))) {
        const status=await api<{codex:CodexState}>("/ai/connections",token);
        setCodex(status.codex);
        if (status.codex!=="configured") return false;
      }
      await api(`${path}/${name}`,token,post(body));
      await refresh();
      if (destination) router.push(`${path}/${destination}`);
      return true;
    } catch (error) {setError((error as Error).message);return false;}
    finally {setBusy(false);}
  }
  async function openPreview(previewId:string) {
    const tab=window.open("about:blank","_blank");
    if (!tab) {setError("Allow pop-ups to open the private preview.");return;}
    tab.opener=null;
    setError("");
    try {
      const result=await api<{url:string}>(`${path}/web-previews/${previewId}/ticket`,token,post());
      tab.location.replace(result.url);
    } catch (error) {
      tab.close();
      setError((error as Error).message);
    }
  }
  async function showHistory(source:HTMLElement) {
    try {
      const rows=await api<RevisionRow[]>(`${path}/web-revisions`,token);
      show("Revision history",<RevisionHistory rows={rows} token={token} path={path}
        current={project?.spec.source_draft?.digest}
        restore={async digest=>{
          if (await command("web-revisions/restore",{revision:project!.revision,digest})) close();
        }}/>,source);
    } catch (error) {setError((error as Error).message);}
  }
  async function openArtifact(id:string,file:string,source:HTMLElement) {
    try {
      const artifact = await api<{data:unknown;digest:string}>(`${path}/artifacts/${id}`,token);
      const record=project?.artifacts?.find(a=>a.id===id);
      const author=project?.team?.find(a=>a.id===record?.assignment_id);
      const fields=typeof artifact.data==="object" && artifact.data!==null ? Object.fromEntries(Object.entries(artifact.data).filter(([key])=>!key.includes("digest"))) : artifact.data;
      show(file,<div className="evidence-stack"><p className="detail-lead">{author?.name ?? "Contributor"} submitted this file{record && ` for revision ${record.revision}`}.</p><section><h3>File contents</h3><Facts value={fields}/></section><Technical value={artifact}/></div>,source);
    } catch (error) {setError((error as Error).message);}
  }
  async function inspectSource(source:HTMLElement) {
    try {
      const draft=await api<{files:{path:string;task_id:string;content:string}[]}>(`${path}/web-source`,token);
      const names=new Map(project?.spec.web_plan?.tasks.map(task=>[task.id,task.title]));
      show(project?.spec.source_draft?.startup_checked ? "Source after sandbox check" : "Unverified source draft",
        <div className="evidence-stack">{draft.files.map(file=>
        <details key={file.path}><summary>{file.path}</summary>
          <p className="muted">{names.get(file.task_id) ?? file.task_id}</p>
          <pre className="overflow-auto">{file.content}</pre>
        </details>)}</div>,source);
    } catch (error) {setError((error as Error).message);}
  }
  async function downloadWebBuild(digest:string,previewId?:string) {
    try {
      const endpoint=previewId ? `${path}/web-previews/${previewId}/export`
        : `${path}/web-build/export?digest=${encodeURIComponent(digest)}`;
      const file=await response(endpoint,token);
      const url=URL.createObjectURL(await file.blob());
      const link=document.createElement("a");
      link.href=url;link.download="project.bundle";link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch (error) {setError((error as Error).message);}
  }
  function compare(decision:Decision,source:HTMLElement) {
    const requester=project?.team?.find(a=>a.agent_id===decision.requester_id)?.name ?? "Orchestrator";
    show(`Why this ${roles[decision.role]?.toLowerCase()}?`,<><p className="detail-lead">{requester} requested this comparison.</p><CompareView decision={decision}/></>,source);
  }
  function inspect(event:LogEvent,source:HTMLElement) {
    if (!project) return;
    const decision=project.decisions?.find(d=>d.id===event.payload.decision_id);
    if (decision) return compare(decision,source);
    show(eventNames[event.kind] ?? event.kind,<EventEvidence event={event} project={project} file={openArtifact}/>,source);
  }
  const runStart = events.findLast(event=>event.kind==="recruitment.started")?.seq ?? 0;
  const latestCheck = events.findLast(event=>event.seq>runStart && (event.kind==="check.passed" || event.kind==="check.failed"));
  const filtered = events.filter(event=>channel==="all"||event.channel===channel);
  const newest = filtered.at(-1)?.seq ?? 0;
  const unread = filtered.filter(event=>event.seq>viewed).length;
  useEffect(()=>{
    if (feed.current && feed.current.clientHeight>0 && following.current) {
      feed.current.scrollTop=feed.current.scrollHeight;
      setViewed(newest);
    }
  },[newest,section,pane]);
  const opened = project && (active.includes(project.status) || ["planning","blocked","stop_unconfirmed"].includes(project.status));
  const lastUpdate = events.at(-1)?.created_at;
  return <main className={section==="workspace" ? "workspace-wrap page" : "wrap page"}>
    <Link href="/projects" className="text-link back"><ArrowLeft size={15}/>Projects</Link>
    {error && <ErrorNotice message={error}/>}
    {!project && <div className="empty-row">{offline ? "Project unavailable. Reconnecting…" : "Loading the project…"}</div>}
    {project && <>
      <div className="page-head project-head">
        <div><div className="chips"><Status value={project.status}/><Badge variant="outline">{project.mode === "live" ? "Live agents" : "Replay"}</Badge></div>
          <h1>{project.spec.goal ?? project.brief}</h1></div>
        <div className="toolbar">
          {project.status==="paused" && <Button variant="outline" onClick={()=>void command("resume")} disabled={busy}><Play data-icon="inline-start"/>Resume</Button>}
          {["recruiting","running","verifying"].includes(project.status) && <Button variant="outline" onClick={()=>void command("pause")} disabled={busy}><Pause data-icon="inline-start"/>Pause</Button>}
          {opened && <Button variant="outline" className="stop-button" onClick={()=>void command("stop")} disabled={busy || project.status==="stopping"}><CircleStop data-icon="inline-start"/>Stop project</Button>}
        </div>
      </div>
      <p className="sr-only" aria-live="polite">{statuses[project.status] ?? project.status}</p>
      {offline && <div className="connection" role="status">Reconnecting{lastUpdate ? ` · Last update ${new Date(lastUpdate).toLocaleTimeString()}` : ""}</div>}
      {!(["brief","plan"].includes(section)) && <nav className="project-nav" aria-label="Project">
        {[["team","Recruitment"],["workspace","Workspace"],["review","Review"],["delivery","Delivery"]].map(([route,label])=>
          <Link href={`${path}/${route}`} aria-current={section===route?"page":undefined} key={route}>{label}</Link>)}
      </nav>}
      {codex && (section==="brief" || section==="plan") && <section className="panel padded evidence-stack" aria-live="polite">
        <h2>{codex==="configured" ? "Local Codex configured" : "Connect local Codex"}</h2>
        <p>{{
          configured:"You can plan or build using the Codex credential in Docker Sandboxes on this computer.",
          disconnected:"Sign in with your own ChatGPT account to use Codex on this computer.",
          connecting:"Finish signing in in the browser opened by Docker Sandboxes.",
          unavailable:"Start Docker Sandboxes and make sure its sbx command is available to the local API.",
          failed:"Sign-in did not finish. Try again or run sbx secret set openai --oauth in your local terminal.",
        }[codex]}</p>
        {codex!=="configured" && codex!=="connecting" && <Button variant="outline" onClick={()=>void connectCodex()}>Sign in with ChatGPT</Button>}
      </section>}
      {section==="brief" && (project.spec.web_plan || (project.web_planning_enabled && !project.workflow_recorded) ?
        <section className="panel padded plan"><h2>Project brief</h2>
          <form className="plan-form" onSubmit={event=>{
            event.preventDefault();
            const data=new FormData(event.currentTarget);
            const brief=String(data.get("brief"));
            const runtime=String(data.get("runtime") ?? "");
            void command("web-plan",{brief,revision:project.revision,...(runtime ? {runtime} : {})},"plan");
          }}>
            <Field><FieldLabel htmlFor="web-brief">What should the project do?</FieldLabel>
              <Textarea id="web-brief" name="brief" defaultValue={project.brief} minLength={8} maxLength={800} required/>
            </Field>
            {!!project.build_profiles?.length && <Field><FieldLabel htmlFor="web-runtime">Build profile</FieldLabel>
              <select id="web-runtime" name="runtime" defaultValue="">
                <option value="">Let AgentHive choose</option>
                {project.build_profiles.map(profile=><option key={profile} value={profile}>{profile}</option>)}
              </select>
            </Field>}
            <Button type="submit" disabled={busy || !project.web_planning_enabled}>{busy ? "Generating plan…" : "Generate plan"}</Button>
          </form>
        </section> : <BriefForm brief={project.brief} categories={project.spec.categories?.join(", ")} busy={busy}
        onSubmit={categories=>command("plan",{categories},"plan")}/>)}
      {section==="plan" && <section className="panel padded plan">
        <h2>{project.spec.web_plan ? "Review project plan" : "Confirm the plan"}</h2>
        {project.spec.web_plan ? <WebPlanReview plan={project.spec.web_plan} path={path}
          approved={project.spec.approved_revision===project.revision} busy={busy}
          canBuild={!!project.local_web_build_enabled && !!project.build_profiles?.includes(project.spec.web_plan.runtime)}
          approve={()=>void command("web-plan/approve",{revision:project.revision})}/> : project.spec.supported ? <>
          <dl className="facts"><div><dt>Currency</dt><dd>{project.spec.currency}</dd></div><div><dt>Users</dt><dd>{project.spec.users}</dd></div>
            <div><dt>Storage</dt><dd>{project.spec.storage}</dd></div><div><dt>Example categories</dt><dd>{project.spec.categories?.join(", ")}</dd></div></dl>
          <Workflow project={project} events={events} compare={compare} file={openArtifact} inspect={inspect} preview/><h3>Acceptance checks</h3><ul className="check-list">{project.spec.acceptance?.map(check=><li key={check}><Check size={16}/>{check}</li>)}</ul>
          <div className="toolbar"><Link className="text-link" href={`${path}/brief`}>Edit assumptions</Link>
            {project.execution_enabled===false ? <p className="muted">Project builds are disabled in this workspace.</p> :
              <Button disabled={busy || project.status!=="planning"} onClick={()=>void command("start",{revision:project.revision},"team?follow=1")}>Start recruitment<ArrowRight data-icon="inline-end"/></Button>}</div>
        </> : <>
          <p>Execution supports expense trackers with monthly category totals. Use these steps to scope your brief.</p>
          <ul className="check-list">{project.spec.acceptance?.map(check=><li key={check}><ArrowRight size={16}/>{check}</li>)}</ul>
          <Link href="/" className="text-link">Start a new brief <ArrowRight size={15}/></Link>
        </>}
        {project.build_run && <section className="evidence-stack">
          <h3>Local build</h3>
          <p role="status">{project.build_run.status==="queued" ? "Queued. Waiting for the local build worker."
            : project.build_run.status==="cleaning" ? "Waiting for sandbox cleanup."
            : project.build_run.cancel_requested && project.build_run.status==="running" ? "Stopping the build…"
            : eventNames["web_build." + (project.build_run.stage ?? project.build_run.status)] ?? project.build_run.status}</p>
          <p className="muted mono">Run {project.build_run.id} · Plan revision {project.build_run.revision}</p>
          {project.build_run.message && <p>{project.build_run.message}</p>}
          {project.build_run.verification && <FunctionalResults report={project.build_run.verification}/>}
          {project.build_run.status==="failed" && project.build_run.verification &&
            project.build_run.revision===project.revision && project.web_planning_enabled &&
            !project.build_run.verification.cases.some(check=>check.error==="browser_unavailable") &&
            <Button variant="outline" disabled={busy} onClick={()=>void command("web-plan",{
              revision:project.revision,repair_run_id:project.build_run!.id,
              brief:"Repair the failed acceptance cases. Keep the other approved behavior unchanged.",
            })}>Plan repair</Button>}
          {project.build_run.tasks && <SwarmTasks tasks={project.build_run.tasks} inspect={async (taskId,source)=>{
            try {
              const handoff=await api<{digest:string;files:{path:string;content:string}[]}>(
                `${path}/web-build/runs/${project.build_run!.id}/tasks/${taskId}/handoff`,token);
              show("Task handoff",<div className="evidence-stack">
                <p>{project.build_run!.tasks?.[taskId]?.title} · <span className="mono">{handoff.digest.slice(0,8)}</span></p>
                {handoff.files.map(file=><details key={file.path}><summary>{file.path}</summary><pre className="mono break">{file.content}</pre></details>)}
              </div>,source);
            } catch (error) {setError((error as Error).message);}
          }}/>}
          {project.local_web_build_enabled && ["queued","running"].includes(project.build_run.status) &&
            !project.build_run.cancel_requested &&
            <Button variant="outline" disabled={busy}
              onClick={()=>void command(`web-build/runs/${project.build_run!.id}/cancel`)}>Cancel build</Button>}
        </section>}
        {project.spec.approved_revision===project.revision && project.spec.web_plan &&
          (project.spec.source_draft || (project.local_web_build_enabled && project.build_profiles?.includes(project.spec.web_plan.runtime))
            || project.draft_profiles?.includes(project.spec.web_plan.runtime)) &&
          <section className="evidence-stack">
            <h3>Project source</h3>
            {project.local_web_build_enabled && project.build_profiles?.includes(project.spec.web_plan.runtime) &&
              <div className="toolbar">
                <Button disabled={busy || ["queued","running","cleaning"].includes(project.build_run?.status ?? "")}
                  onClick={()=>void command("web-build",{revision:project.revision,swarm:true})}>Build with agent swarm</Button>
                <Button variant="outline" disabled={busy || ["queued","running","cleaning"].includes(project.build_run?.status ?? "")}
                  onClick={()=>void command("web-build",{revision:project.revision})}>Build with one agent</Button>
              </div>}
            {project.spec.source_draft ? <>
              <p className="muted">{project.spec.source_draft.files.length} files · {project.spec.source_draft.functional_checked
                ? "Approved functional checks passed."
                : project.spec.source_draft.startup_checked
                ? project.spec.source_draft.check_kind==="command_exit"
                  ? "Command completed. Features unverified." : "Startup check passed. Features unverified."
                : "Unverified draft"}</p>
              <p className="commit"><GitCommitHorizontal size={18}/>
                <span className="mono break" title="Source revision digest">{project.spec.source_draft.digest}</span>
              </p>
              <Button variant="outline" onClick={event=>void inspectSource(event.currentTarget)}>Inspect files</Button>
              {project.spec.source_draft.startup_checked && <Button variant="outline"
                onClick={()=>void downloadWebBuild(project.spec.source_draft!.digest)}>Download Git bundle</Button>}
              {project.local_web_build_enabled && project.spec.source_draft.startup_checked &&
                project.spec.source_draft.check_kind==="http" &&
                (!project.web_preview || !["queued","starting","ready","cleaning"].includes(project.web_preview.status)) &&
                <Button disabled={busy} onClick={()=>void command("web-previews",{digest:project.spec.source_draft!.digest})}>
                  {project.web_preview ? "Relaunch preview" : "Prepare preview"}
                </Button>}
              {project.local_web_build_enabled && project.spec.source_draft.startup_checked &&
                <details><summary>Request changes</summary>
                  <form className="plan-form" onSubmit={event=>{
                    event.preventDefault();
                    const data=new FormData(event.currentTarget);
                    void command("web-plan",{brief:String(data.get("changes")),revision:project.revision,
                      base_digest:project.spec.source_draft!.digest});
                  }}>
                    <Field><FieldLabel htmlFor="revision-changes">What should change?</FieldLabel>
                      <Textarea id="revision-changes" name="changes" minLength={8} maxLength={800} required/>
                    </Field>
                    <Button type="submit" disabled={busy}>Plan changes</Button>
                  </form>
                </details>}
            </> : project.draft_profiles?.includes(project.spec.web_plan.runtime) && <Button variant="outline" disabled={busy || !project.web_planning_enabled}
              onClick={()=>void command("web-source",{revision:project.revision})}
            >{busy ? "Generating source…" : "Generate source draft"}</Button>}
          </section>}
        {project.local_web_build_enabled && project.spec.web_plan && <>
          {project.web_preview && <section className="evidence-stack">
            <h3>Private preview</h3>
            <p role="status"><Status value={project.web_preview.status}/> · Source <code>{project.web_preview.digest.slice(0,12)}</code></p>
            {project.web_preview.message && <p>{project.web_preview.message}</p>}
            {project.web_preview.status==="queued" && <p className="muted">Waiting for the local preview gateway on port 8010.</p>}
            <div className="toolbar">
              {project.web_preview.status==="ready" &&
                <Button onClick={()=>void openPreview(project.web_preview!.id)}>Open preview</Button>}
              <Button variant="outline" onClick={()=>void downloadWebBuild(project.web_preview!.digest,project.web_preview!.id)}>
                Download preview source
              </Button>
              {["queued","starting","ready"].includes(project.web_preview.status) &&
                <Button variant="outline" disabled={busy}
                  onClick={()=>void command(`web-previews/${project.web_preview!.id}/close`)}>Close preview</Button>}
            </div>
          </section>}
          <Button variant="outline" onClick={event=>void showHistory(event.currentTarget)}>Revision history</Button>
        </>}
      </section>}
      {section==="team" && <div className="team-board"><Team project={project} onDecision={compare}/>
        {project.status==="blocked" && <Retry project={project} events={events} busy={busy} execute={()=>void command("start",{revision:project.revision})}/>}</div>}
      {section==="workspace" && <><div className="pane-switch" aria-label="Workspace view">{["plan","activity"].map(key=><Button key={key} variant="outline" aria-pressed={pane===key} onClick={()=>setPane(key)}>{key==="plan"?"Plan":"Activity"}</Button>)}</div>
        <div className="workspace swarm-workspace" data-pane={pane}>
        <Workflow project={project} events={events} file={openArtifact} compare={compare} inspect={inspect}/>
        <section className="timeline panel"><div className="timeline-head"><h2>{channel==="all" ? "Project timeline" : channels[channel as keyof typeof channels]}</h2>
          <label><span className="sr-only">Activity channel</span><select value={channel} onChange={e=>setChannel(e.target.value)}><option value="all">All activity</option>{Object.entries(channels).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
          {unread ? <Button type="button" variant="outline" size="sm" onClick={()=>{
            if (feed.current) feed.current.scrollTop=feed.current.scrollHeight;
            following.current=true;setViewed(newest);
          }}>{unread} new {unread===1?"update":"updates"}</Button> : <span className="mono">{filtered.length} updates</span>}</div>
          <div className="timeline-feed" ref={feed} tabIndex={0} aria-label="Timeline updates" onScroll={event=>{
            const element=event.currentTarget;
            following.current=element.scrollHeight-element.scrollTop-element.clientHeight<32;
            if (following.current) setViewed(newest);
          }}>{filtered.map(event=>
            <TimelineRow key={event.id} event={event} project={project} inspect={source=>inspect(event,source)}/>)}
            {!filtered.length && <div className="empty-row"><Inbox size={17}/>No updates in this channel.</div>}
          </div>
          {project.status==="blocked" && <Retry project={project} events={events} busy={busy} execute={()=>void command("start",{revision:project.revision},"team?follow=1")}/>}
          <MessageForm disabled={busy || !active.includes(project.status)} team={project.team ?? []} send={(body,recipient)=>command("messages",{body,recipient})}/>
        </section>
      </div></>}
      {section==="review" && <Review event={latestCheck} inspect={source=>latestCheck && inspect(latestCheck,source)}/>}
      {section==="delivery" && <Delivery project={project} token={token} path={path} setError={setError}/>}
    </>}
    {drawer && <EvidenceSheet title={drawer.title} close={close}>{drawer.body}</EvidenceSheet>}
  </main>;
}

function SwarmTasks({tasks,inspect}:{tasks:Record<string,BuildTask>;inspect:(id:string,source:HTMLElement)=>void}) {
  return <ol className="plain-list">{Object.entries(tasks).map(([id,task])=><li key={id} className="panel padded evidence-stack">
    <h4>{task.title}</h4>
    <p>{task.agent?.name ?? roles[task.role]} · <Status value={task.status}/></p>
    {task.message && <p>{task.message}</p>}
    {task.status==="waiting" && task.depends_on.length>0 &&
      <p className="muted">After {task.depends_on.map(key=>tasks[key]?.title ?? key).join(", ")}</p>}
    {!!task.inputs?.length && <p className="muted">Received {task.inputs.map(({task_id,digest})=>
      <Button key={task_id} variant="ghost" size="sm" onClick={event=>inspect(task_id,event.currentTarget)}>
        {tasks[task_id]?.title ?? task_id} · {digest.slice(0,8)}
      </Button>)}</p>}
    {task.output && <div className="toolbar">
      <p className="muted">Submitted {task.output.files.join(", ")} · <span className="mono">{task.output.digest.slice(0,8)}</span></p>
      <Button variant="outline" size="sm" onClick={event=>inspect(id,event.currentTarget)}>Inspect handoff</Button>
    </div>}
    {task.agent && <details>
      <summary>Why {task.agent.name}?</summary>
      <p>Highest available score for {roles[task.role]}. {task.agent.matched.length
        ? `Matched skills include ${task.agent.matched.join(", ")}.` : "Selected using role evidence and reputation."}</p>
      <p className="muted">Scores use skill match (50%), role benchmarks (25%), and reputation (25%).</p>
      <ul>{task.candidates?.map(candidate=><li key={candidate.version_id}>
        {candidate.name} · {candidate.score.toFixed(1)} · {candidate.evidence}
        {!candidate.available && " · Already working on another task"}
      </li>)}</ul>
    </details>}
  </li>)}</ol>;
}

type RevisionRow = {digest:string;revision:number;runtime:string;restored_from:string|null};

function RevisionHistory({rows,token,path,current,restore}:{rows:RevisionRow[];token:string;path:string;current?:string;restore:(digest:string)=>Promise<void>}) {
  const [changes,setChanges]=useState<{path:string;diff:string;truncated:boolean}[]>();
  const [error,setError]=useState("");
  const [restoring,setRestoring]=useState<string>();
  const baseline=current ?? rows[0]?.digest;
  async function compare(digest:string) {
    setError("");
    try {
      const query=new URLSearchParams({left:digest,right:baseline ?? digest});
      setChanges(await api(`${path}/web-revisions/compare?${query}`,token));
    } catch (error) {setError((error as Error).message);}
  }
  return <div className="evidence-stack">
    <ErrorNotice message={error}/>
    {!rows.length && <p>Build the project to save its first revision.</p>}
    {rows.map(row=><section key={row.digest} className="panel padded evidence-stack">
      <h3>Revision {row.revision}{row.digest===current && " · Current"}</h3>
      <p>{row.runtime} · <code>{row.digest.slice(0,12)}</code></p>
      {row.restored_from && <p>Restored from <code>{row.restored_from.slice(0,12)}</code></p>}
      {row.digest!==baseline && <Button variant="outline" onClick={()=>void compare(row.digest)}>Compare to latest</Button>}
      {row.digest!==current && <Button variant="outline" disabled={!!restoring&&restoring!==row.digest}
        onClick={()=>restoring===row.digest ? void restore(row.digest) : setRestoring(row.digest)}>
        {restoring===row.digest ? "Confirm restore" : "Restore as new revision"}
      </Button>}
      {restoring===row.digest && <Button variant="ghost" onClick={()=>setRestoring(undefined)}>Cancel</Button>}
    </section>)}
    {changes && <section className="evidence-stack"><h3>File changes</h3>
      {!changes.length && <p>The source files match.</p>}
      {changes.map(change=><details key={change.path}><summary>{change.path}</summary>
        <pre className="mono break">{change.diff}</pre>{change.truncated&&<p>Diff shortened for display.</p>}
      </details>)}
    </section>}
  </div>;
}

function FunctionalResults({report}:{report:VerificationReport}) {
  const passed=report.cases.filter(check=>check.passed).length;
  return <details open={!report.passed}>
    <summary>{passed} of {report.cases.length} functional checks passed</summary>
    <p className="muted">Source <code>{report.digest.slice(0,12)}</code> · Plan revision {report.revision}</p>
    <ol className="plain-list">{report.cases.map((check,index)=><li key={index} className="evidence-stack">
      <p><Status value={check.passed?"passed":"failed"}/> {check.title}</p>
      {check.error && <p>{check.error.replaceAll("_"," ")}</p>}
      <ul className="plain-list">{check.assertions.map(assertion=><li key={assertion.label}>
        {assertion.label}{assertion.path?.length ? ` (${assertion.path.join(".")})` : ""}
        {" · "}Expected <code>{JSON.stringify(assertion.expected)}</code>
        {assertion.observed !== undefined && <> · Observed <code>{JSON.stringify(assertion.observed)}</code></>}
        {" · "}{assertion.passed?"Matched":"Did not match"}
      </li>)}</ul>
    </li>)}</ol>
  </details>;
}

function WebPlanReview({plan,path,approved,busy,canBuild,approve}:{plan:WebPlan;path:string;approved:boolean;busy:boolean;canBuild:boolean;approve:()=>void}) {
  const taskNames=new Map(plan.tasks.map(task=>[task.id,task.title]));
  return <div className="evidence-stack">
    <h3>{plan.title}</h3><p>{plan.deliverable}</p>
    {plan.reason ? <ErrorNotice message={plan.reason}/> : <>
      <dl className="facts"><div><dt>Build profile</dt><dd>{plan.runtime}</dd></div></dl>
      <p className="muted">{canBuild ? "A local sandbox is available for this profile." : "Local builds are unavailable for this profile in this workspace."}</p>
      <ol className="check-list">{plan.tasks.map(task=><li key={task.id}>
        <div className="evidence-stack">
          <h4>{task.title}</h4>
          <p>{task.outcome}</p>
          <p className="muted">{roles[task.role]} · {task.skills.join(", ")}</p>
          <p>{task.depends_on.length ? `After ${task.depends_on.map(id=>taskNames.get(id)).join(", ")}` : "Can start immediately"}</p>
          <ul className="plain-list" aria-label="Acceptance checks">{task.checks.map((check,index)=><li key={index}>{check}</li>)}</ul>
        </div>
      </li>)}</ol>
      <h4>Executable acceptance checks</h4>
      {plan.acceptance?.length ? <ol className="plain-list">{plan.acceptance.map((check,index)=>
        <li key={index} className="evidence-stack">
          <strong>{check.title}</strong>
          <p>{taskNames.get(check.task_id)} · {check.kind==="http"
            ? `${check.method} ${check.path} → HTTP ${check.status}`
            : check.kind==="cli" ? `${check.args.length ? check.args.join(" ") : "No arguments"} → exit ${check.exit_code}`
            : `Browser ${check.path} → see “${check.visible_text}”`}</p>
          {check.kind==="browser" && !!check.steps.length && <ol className="plain-list">
            {check.steps.map((step,i)=><li key={i}>{step.action==="fill" ? "Fill" : "Click"} {step.label}
              {step.value && <> with <code>{step.value}</code></>}</li>)}
          </ol>}
          {check.kind==="http" && check.body && <p>Input <code>{JSON.stringify(check.body)}</code></p>}
          {check.contains && <p>Requires text <code>{check.contains}</code></p>}
          {check.kind==="http" && check.json_match && <p>JSON field <code>{check.json_match.path.join(".") || "root"}</code>
            {" "}equals <code>{JSON.stringify(check.json_match.equals)}</code></p>}
        </li>)}</ol> : <p className="muted">This plan has no executable feature checks. A build can report startup only.</p>}
    </>}
    <div className="toolbar">
      <Link className="text-link" href={`${path}/brief`}>Edit brief</Link>
      {!plan.reason && (approved ? <Badge>Plan approved</Badge> :
        <Button disabled={busy} onClick={approve}>Approve plan</Button>)}
    </div>
  </div>;
}

function BriefForm({brief,categories,busy,onSubmit}:{brief:string;categories?:string;busy:boolean;onSubmit:(value:string)=>void}) {
  return <section className="panel padded plan"><h2>Project brief</h2><p className="brief-quote">{brief}</p>
    <form className="plan-form" onSubmit={event=>{event.preventDefault();onSubmit(String(new FormData(event.currentTarget).get("categories")));}}>
      <Field><FieldLabel htmlFor="categories">Example categories</FieldLabel><Input id="categories" name="categories" defaultValue={categories ?? "Food, Transit, Other"} maxLength={120} required/></Field>
      <dl className="facts"><div><dt>Currency</dt><dd>INR</dd></div><div><dt>Access</dt><dd>Single user</dd></div><div><dt>Persistence</dt><dd>Local SQLite</dd></div></dl>
      <Button type="submit" disabled={busy}>Review plan<ArrowRight data-icon="inline-end"/></Button>
    </form>
  </section>;
}

function Retry({project,events,busy,execute}:{project:Project;events:LogEvent[];busy:boolean;execute:()=>void}) {
  const reason = events.findLast(event=>event.kind==="project.blocked")?.payload.reason;
  return <div className="retry"><p>{reason ?? "Independent verification found a problem. Review the recorded checks."}</p>
    {project.revision < 3 && <Button variant="outline" disabled={busy} onClick={execute}>Retry recruitment</Button>}</div>;
}

function Team({project,onDecision}:{project:Project;onDecision:(value:Decision,source:HTMLElement)=>void}) {
  const [effects,setEffects] = useState(false);
  useEffect(()=>{
    const sync=()=>setEffects(!document.hidden && localStorage.getItem("agenthive.effects")!=="off");
    sync();
    document.addEventListener("visibilitychange",sync);
    return ()=>document.removeEventListener("visibilitychange",sync);
  },[]);
  return <section className="panel padded"><h2>Recruitment</h2><div className="team-roles">
    {Object.entries(roles).map(([role,label])=>{
      const agent = project.team?.findLast(row=>row.role===role);
      const decision = project.decisions?.findLast(row=>row.role===role);
      return <div className="team-role" key={role} data-accepted={effects && project.status==="recruiting" && agent?.status==="running" ? agent.id : undefined}>
        <span className="agent-icon"><Users size={19}/></span><div>
        <h3>{label}</h3><p>{agent?.name ?? (decision ? decision.winner_id ? "Awaiting invitation" : "No eligible agent" : "Waiting for discovery")}</p></div>
        {agent && <Status value={agent.status}/>}
        {decision && <Button variant="outline" size="sm" onClick={event=>onDecision(decision,event.currentTarget)}>Why this agent?</Button>}</div>;
    })}
  </div>
  {project.decisions?.map(decision=><div className="shortlist" key={decision.id}>
    <h3>{roles[decision.role]} shortlist</h3><Table><TableHeader><TableRow><TableHead>Agent</TableHead><TableHead>Score</TableHead><TableHead>Evidence</TableHead></TableRow></TableHeader>
    <TableBody>{decision.candidates.map(candidate=><TableRow key={candidate.id}><TableCell>{candidate.name}</TableCell>
      <TableCell>{candidate.score?.toFixed(1) ?? "—"}</TableCell><TableCell>{candidate.exclusions.join(", ") || candidate.matched.join(", ")}</TableCell></TableRow>)}</TableBody></Table>
  </div>)}</section>;
}

function TimelineRow({event,project,inspect}:{event:LogEvent;project:Project;inspect:(source:HTMLElement)=>void}) {
  const title = eventNames[event.kind] ?? event.kind.replaceAll(".", " ");
  return <article className="timeline-row">
    <span className="event-icon" data-channel={event.channel}>{event.channel==="checks" ? <ListChecks size={16}/> :
      event.channel==="builds" ? <FileCode2 size={16}/> : <Users size={16}/>}</span>
    <div className="event-copy"><div className="event-heading"><strong>{title}</strong>
      <time className="mono">{new Date(event.created_at).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}</time></div>
      <p>{eventSummary(event,project)}</p>{event.kind==="message.sent" && <p>{event.payload.body}</p>}
      {Object.keys(event.payload).length>0 &&
        <button className="subtle-link" type="button" onClick={click=>inspect(click.currentTarget)}>Inspect evidence <ArrowUpRight size={12}/></button>}
    </div>
  </article>;
}

function latestArtifacts(project:Project) {
  const files = new Map<string,NonNullable<Project["artifacts"]>[number]>();
  for (const artifact of project.artifacts ?? []) {
    if (artifact.revision >= (files.get(artifact.file)?.revision ?? 0)) files.set(artifact.file,artifact);
  }
  return Array.from(files.values());
}

function MessageForm({disabled,team,send}:{disabled:boolean;team:NonNullable<Project["team"]>;
  send:(body:string,recipient:string|null)=>Promise<boolean>}) {
  const [body,setBody] = useState("");
  const [recipient,setRecipient] = useState("");
  return <form className="message-form" onSubmit={async event=>{
    event.preventDefault();if (body.trim() && await send(body.trim(),recipient || null)) setBody("");
  }}><label className="sr-only" htmlFor="recipient">Recipient</label>
    <select id="recipient" disabled={disabled} value={recipient} onChange={event=>setRecipient(event.target.value)}>
      <option value="">Team</option>{team.filter(row=>["running","submitted"].includes(row.status)).map(agent=>
        <option value={agent.id} key={agent.id}>{agent.name}</option>)}</select>
    <label className="sr-only" htmlFor="message">Message</label><Input id="message" placeholder="Message the team…" value={body}
      onChange={event=>setBody(event.target.value)} disabled={disabled} maxLength={500}/>
    <Button type="submit" aria-label="Send message" disabled={disabled||!body.trim()} size="icon"><Send/></Button>
  </form>;
}

function Review({event,inspect}:{event?:LogEvent;inspect:(source:HTMLElement)=>void}) {
  const evidence = event?.payload.evidence;
  return <section className="panel padded"><div className="spread"><h2>Independent verification</h2>
    {evidence && <Status value={evidence.passed?"passed":"failed"}/>}</div>
    {evidence ? <>
      <ul className="check-list">{evidence.hidden.map(item=><li key={item.id}><Status value={item.passed?"passed":"failed"}/>{item.id.replaceAll("_"," ")}</li>)}</ul>
      <p>QA mutation check · {evidence.mutant_detected ? "Detected incorrect totals" : "Detection failed"}</p>
      <Button variant="outline" onClick={event=>inspect(event.currentTarget)}>View exact checks</Button>
    </> : <p className="muted">Checks appear after the three contributions are assembled.</p>}
  </section>;
}

function Delivery({project,token,path,setError}:{project:Project;token:string;path:string;setError:(error:string)=>void}) {
  const [preview,setPreview] = useState(false);
  const [downloading,setDownloading] = useState(false);
  async function download() {
    setDownloading(true);
    try {
      const file = await response(`${path}/export?format=bundle`,token);
      const url = URL.createObjectURL(await file.blob());
      const link = document.createElement("a");
      link.href=url;link.download="project.bundle";link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch (error) {setError((error as Error).message);}
    finally {setDownloading(false);}
  }
  return <section className="panel padded delivery"><h2>Delivery</h2>
    {project.status==="delivered" && project.accepted_commit ? <>
      <p className="commit"><GitCommitHorizontal size={18}/><span className="mono break">{project.accepted_commit}</span></p>
      <div className="toolbar"><Button onClick={()=>setPreview(value=>!value)}>{preview ? "Close preview":"Open preview"}</Button>
        <Button variant="outline" onClick={()=>void download()} disabled={downloading}><Download data-icon="inline-start"/>Download Git bundle</Button></div>
      {preview && <Preview path={path} token={token}/>}
      <h3>Run locally</h3><pre>git clone project.bundle expense-tracker{"\n"}cd expense-tracker{"\n"}python -m pip install -r requirements.txt{"\n"}python app.py</pre>
      <h3>Contributed files</h3><ul className="plain-list">{latestArtifacts(project).map(row=><li key={row.id}>{row.file}</li>)}</ul>
    </> : <p className="muted">Preview and Git export become available after independent verification passes.</p>}
  </section>;
}

function Preview({path,token}:{path:string;token:string}) {
  const date = new Date().toLocaleDateString("en-CA");
  const [month,setMonth] = useState(/^[0-9]{4}-/.test(date) ? date.slice(0,7) : new Date().toISOString().slice(0,7));
  const [rows,setRows] = useState<{id:string;amount_paise:number;category:string;date:string}[]>([]);
  const [totals,setTotals] = useState<Record<string,number>>({});
  const [config,setConfig] = useState<{title:string;empty:string;loading:string;invalid:string}>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const [revision,setRevision] = useState(0);
  const [loading,setLoading] = useState(true);
  const url = path + "/preview";
  useEffect(()=>{
    const controller = new AbortController();
    api<typeof config>(url+"/config",token,{signal:controller.signal}).then(setConfig).catch(error=>{
      if (!controller.signal.aborted) setError(error.message);
    });
    return ()=>controller.abort();
  },[url,token]);
  useEffect(()=>{
    if (!month) return;
    const controller = new AbortController();
    setLoading(true);
    const query = "?month=" + encodeURIComponent(month);
    Promise.all([api<typeof rows>(url+"/expenses"+query,token,{signal:controller.signal}),
      api<typeof totals>(url+"/totals"+query,token,{signal:controller.signal})])
      .then(([rows,totals])=>{setRows(rows);setTotals(totals);})
      .catch(error=>{if (!controller.signal.aborted) setError(error.message);})
      .finally(()=>{if (!controller.signal.aborted) setLoading(false);});
    return ()=>controller.abort();
  },[month,revision,token,url]);
  const money = (value:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(value/100);
  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;const values = new FormData(form);
    const raw = String(values.get("amount"));
    if (!/^\d+(\.\d{1,2})?$/.test(raw)) {setError(config?.invalid ?? "Enter a valid amount");return;}
    const [whole,fraction=""] = raw.split(".");
    const amount = Number(whole)*100+Number(fraction.padEnd(2,"0"));
    const selectedDate=String(values.get("date"));
    setBusy(true);setError("");
    try {
      await api(url+"/expenses",token,post({amount_paise:amount,category:values.get("category"),date:selectedDate}));
      setMonth(selectedDate.slice(0,7));setRevision(value=>value+1);form.reset();
    } catch (error) {setError((error as Error).message);}
    finally {setBusy(false);}
  }
  return <div className="panel padded preview"><h3>{config?.title ?? "Expense tracker"}</h3><ErrorNotice message={error}/>
    <form className="preview-form" onSubmit={submit}>
      <Field><FieldLabel htmlFor="amount">Amount (₹)</FieldLabel><Input name="amount" id="amount" inputMode="decimal" required/></Field>
      <Field><FieldLabel htmlFor="category">Category</FieldLabel><Input name="category" id="category" required maxLength={30}/></Field>
      <Field><FieldLabel htmlFor="date">Date</FieldLabel><Input type="date" name="date" id="date" defaultValue={month+"-01"} required/></Field>
      <Button type="submit" disabled={busy}>Add expense</Button>
    </form>
    <Field className="month-input"><FieldLabel htmlFor="month">Month</FieldLabel><Input id="month" type="month" value={month} onChange={event=>setMonth(event.target.value)}/></Field>
    <h3>Category totals</h3><dl className="facts">{Object.entries(totals).map(([name,total])=><div key={name}><dt>{name}</dt><dd>{money(total)}</dd></div>)}</dl>
    <h3>Transactions</h3>
    {loading ? <p role="status">{config?.loading ?? "Loading expenses…"}</p> : !rows.length ? <p>{config?.empty ?? "No expenses for this month."}</p> :
      <ul className="transactions">{rows.map(row=><li key={row.id}><span>{row.date} · {row.category} · {money(row.amount_paise)}</span>
        <Button variant="outline" size="sm" onClick={async()=>{
          setError("");try {await api(url+`/expenses?expense_id=${row.id}`,token,{method:"DELETE"});setRevision(value=>value+1);}
          catch (error) {setError((error as Error).message);}
        }}>Delete</Button></li>)}</ul>}
  </div>;
}
