"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useRef, useState } from "react";
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, AudioLines, Check, ChevronRight,
  Command, FolderOpen, Network, Orbit, ShieldCheck, Sparkles, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Meteors } from "@/components/ui/meteors";
import { Agent, Project, Runtime, api, post, roles, supabase } from "@/lib/hive";
import { ErrorNotice, Status } from "./feedback";
import { ProjectView } from "./project";
import { LabView } from "./lab";
import { ArchitectureView } from "./architecture";

const sample = "Track my expenses and show monthly totals by category.";

function Nav({section, runtime, onSignOut}:{section?:string;runtime?:Runtime;onSignOut?:()=>void}) {
  return <header className="topbar"><div className="top-inner">
    <Link href="/" className="brand" aria-label="AgentHive home"><span className="brand-mark"><ArrowDownRight size={20}/></span>AgentHive</Link>
    <nav aria-label="Main">
      <Link href="/projects" aria-current={section==="projects" ? "page" : undefined}><FolderOpen size={15}/>Projects</Link>
      <Link href="/discover" aria-current={["discover","agents"].includes(section ?? "") ? "page" : undefined}><Users size={15}/>Agents</Link>
      <Link href="/security" aria-current={section==="security" ? "page" : undefined}><ShieldCheck size={15}/>Security</Link>
      <Link href="/architecture" aria-current={section==="architecture" ? "page" : undefined}><Network size={15}/>Architecture</Link>
    </nav>
    <div className="nav-end">
      {runtime && <span className="runtime-label"><span/>{runtime.mode === "live" ? "Live runtime" : "Replay runtime"}</span>}
      {onSignOut && <button className="account" type="button" title="Sign out of test account" aria-label="Sign out of test account" onClick={onSignOut}>
        <Avatar><AvatarFallback>TS</AvatarFallback></Avatar>
      </button>}
    </div>
  </div></header>;
}

function SignIn({runtime,error,onLocal}:{runtime?:Runtime;error:string;onLocal:()=>void}) {
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  async function login(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    const data = new FormData(event.currentTarget);
    setBusy(true);
    try {
      const {error} = await supabase.auth.signInWithPassword({email:String(data.get("email")),password:String(data.get("password"))});
      setMessage(error ? "Check the test email and password." : "");
    } catch { setMessage("The test sign-in service is unavailable."); }
    finally { setBusy(false); }
  }
  return <main className="wrap centered">
    <div className="sign-in panel">
      <span className="brand-mark"><Orbit size={22}/></span>
      <h1>Open your workspace</h1>
      <ErrorNotice message={error || message}/>
      {runtime?.local_test_auth ? <Button onClick={onLocal}><ArrowRight data-icon="inline-end"/>Open local test workspace</Button> :
        supabase ? <form onSubmit={login}><FieldGroup>
          <Field><FieldLabel htmlFor="email">Test email</FieldLabel><Input id="email" type="email" name="email" required autoComplete="username"/></Field>
          <Field><FieldLabel htmlFor="password">Password</FieldLabel><Input id="password" type="password" name="password" required autoComplete="current-password"/></Field>
          <Button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        </FieldGroup></form> : <p>{runtime ? "Connect a Supabase test project or enable local test sign-in." : "Connecting to AgentHive…"}</p>}
    </div>
  </main>;
}

export function Hive({segments}:{segments:string[]}) {
  const [root,id,section] = segments;
  const [runtime,setRuntime] = useState<Runtime>();
  const [token,setToken] = useState("");
  const [error,setError] = useState("");
  useEffect(() => {
    const cancel = new AbortController();
    let alive = true;
    api<Runtime>("/config","",{signal:cancel.signal}).then(value => {
      if (!alive) return;
      setRuntime(value);
      if (value.local_test_auth && sessionStorage.getItem("agenthive.test") !== "signed-out") {
        setToken("agenthive-local-test");
      }
    }).catch(() => { if (alive) setError("Could not connect to the AgentHive API."); });
    const listener = supabase?.auth.onAuthStateChange((_event,session) => {
      if (alive) setToken(session?.access_token ?? "");
    }).data.subscription;
    return () => { alive = false; cancel.abort(); listener?.unsubscribe(); };
  },[]);
  const signOut = () => {
    setToken("");
    if (runtime?.local_test_auth) sessionStorage.setItem("agenthive.test","signed-out");
    else void supabase?.auth.signOut();
  };
  let content: ReactNode;
  if (root === "architecture") content = <ArchitectureView userFlow={id==="user-flow"}/>;
  else if (!token || !runtime) content = <SignIn runtime={runtime} error={error} onLocal={() => {
    sessionStorage.removeItem("agenthive.test");
    setToken("agenthive-local-test");
  }}/>;
  else if (root === "security") content = <LabView token={token} enabled={runtime.lab_mode}/>;
  else if (root === "agents") content = <AgentView key={id} token={token} id={id}/>;
  else if (root === "discover") content = <Directory token={token}/>;
  else if (root === "projects" && id) content = <ProjectView key={id} token={token} id={id} section={section ?? "workspace"}/>;
  else if (root === "projects") content = <Projects token={token}/>;
  else content = <HomeView token={token}/>;
  return <>
    <a href="#content" className="skip-link">Skip to content</a>
    <Nav section={root} runtime={runtime} onSignOut={token ? signOut : undefined}/>
    <div id="content" tabIndex={-1}>{content}</div>
    <footer className="footer"><div className="wrap"><span>AgentHive</span><span>Synthetic test workspace</span></div></footer>
  </>;
}

function HomeView({token}:{token:string}) {
  const router = useRouter();
  const [brief,setBrief] = useState("");
  const [projects,setProjects] = useState<Project[]>([]);
  const [agents,setAgents] = useState<Agent[]>([]);
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  const [effects,setEffects] = useState(true);
  const [visible,setVisible] = useState(false);
  const sending = useRef(false);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    setBrief(sessionStorage.getItem("agenthive.brief") ?? "");
    setEffects(localStorage.getItem("agenthive.effects") !== "off");
    const media = window.matchMedia("(prefers-reduced-motion: reduce), (max-width: 600px)");
    const sync = () => setVisible(!document.hidden && !media.matches);
    sync();
    media.addEventListener("change",sync);
    document.addEventListener("visibilitychange",sync);
    return () => {media.removeEventListener("change",sync);document.removeEventListener("visibilitychange",sync);};
  },[]);
  useEffect(() => {
    const controller = new AbortController();
    const options = {signal:controller.signal};
    Promise.all([api<Project[]>("/projects",token,options),api<Agent[]>("/agents",token,options)])
      .then(([p,a]) => {setProjects(p);setAgents(a);})
      .catch(error => {if (!controller.signal.aborted) setError(error.message);})
      .finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  },[token]);
  async function create(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current) return;
    sending.current = true;
    setBusy(true); setError("");
    try {
      const row = await api<Project>("/projects",token,post({brief}));
      sessionStorage.removeItem("agenthive.brief");
      router.push(`/projects/${row.id}/brief`);
    } catch (error) { setError((error as Error).message); }
    finally { sending.current = false; setBusy(false); }
  }
  function change(value:string) {
    setBrief(value);
    sessionStorage.setItem("agenthive.brief",value);
  }
  const picks = Object.keys(roles).flatMap(role => agents.filter(value => value.role===role).slice(0,1));
  return <main>
    <section className="hero">
      <div className="hero-field" aria-hidden="true">
        <div className="star-field"/>
        {effects && visible && <Meteors number={5}/>}
      </div>
      <div className="hero-content">
        <div className="hero-mark" aria-hidden="true"><Orbit size={27} strokeWidth={1.5}/></div>
        <h1>What would you like to build?</h1>
        <p>Describe an idea. AgentHive finds specialists, coordinates their work, and verifies what they deliver.</p>
        <form className="composer" onSubmit={create}>
          <Field><FieldLabel htmlFor="brief" className="sr-only">Project brief</FieldLabel>
            <Textarea id="brief" ref={field} value={brief} onChange={event=>change(event.target.value)} required
              minLength={8} maxLength={800} placeholder="Describe the project you have in mind…" rows={3}/>
          </Field>
          <div className="composer-footer">
            <Button variant="ghost" size="sm" type="button" onClick={()=>{change(sample);field.current?.focus();}}><Sparkles data-icon="inline-start"/>Try an expense tracker</Button>
            <Button type="submit" disabled={busy || brief.trim().length < 8}>{busy ? "Creating draft…" : "Build my team"}<ArrowUpRight data-icon="inline-end"/></Button>
          </div>
        </form>
        <ErrorNotice message={error}/>
      </div>
      <button className="effects" type="button" aria-pressed={effects} onClick={()=>{
        setEffects(!effects);localStorage.setItem("agenthive.effects",effects?"off":"on");
      }}><AudioLines size={14}/> Meteor effects {effects ? "on" : "off"}</button>
    </section>
    <div className="wrap home-body">
      <section className="section">
        <div className="section-head"><h2>Recent projects</h2><Link className="text-link" href="/projects">All projects <ArrowRight size={15}/></Link></div>
        <ProjectList projects={projects.slice(0,4)} loading={loading}/>
      </section>
      <section className="section">
        <div className="section-head"><h2>Agent directory</h2><Link className="text-link" href="/discover">Browse agents <ArrowRight size={15}/></Link></div>
        {picks.length ? <div className="directory-grid">{picks.map(entry=><AgentCard key={entry.id} agent={entry}/>)}</div> :
          <div className="empty-row">{loading ? "Loading the directory…" : "The test registry is empty."}</div>}
      </section>
    </div>
  </main>;
}

function nextSection(project:Project) {
  return project.status === "draft" ? "brief" : project.status === "planning" ? "plan" :
    project.status === "delivered" ? "delivery" : project.status === "recruiting" ? "team?follow=1" : "workspace";
}

function ProjectList({projects,loading}:{projects:Project[];loading:boolean}) {
  if (!projects.length) return <div className="empty-row"><FolderOpen size={18}/><span>{loading ? "Loading projects…" : "Projects you start will appear here."}</span></div>;
  return <div className="panel project-table">{projects.map(project=><Link key={project.id}
    href={`/projects/${project.id}/${nextSection(project)}`} className="project-row">
    <span className="project-title"><FolderOpen size={17}/>{project.spec.goal ?? project.brief}</span>
    <Status value={project.status}/><ChevronRight size={16}/>
  </Link>)}</div>;
}

function Projects({token}:{token:string}) {
  const {data,loading,error} = useDirectory<Project[]>("/projects",token);
  return <main className="wrap page"><div className="page-head"><div><h1>Projects</h1><p>Follow your briefs from recruitment to delivery.</p></div>
    <Link className="action-link" href="/">New project <ArrowUpRight size={16}/></Link></div>
    <ErrorNotice message={error}/><ProjectList projects={data ?? []} loading={loading}/></main>;
}

function useDirectory<T>(path:string,token:string) {
  const [data,setData] = useState<T>();
  const [error,setError] = useState("");
  const [loading,setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    api<T>(path,token,{signal:controller.signal}).then(setData).catch(error=>{
      if (!controller.signal.aborted) setError(error.message);
    }).finally(()=>{if (!controller.signal.aborted) setLoading(false);});
    return ()=>controller.abort();
  },[path,token]);
  return {data,error,loading};
}

const roleGlyphs: Record<string,typeof Orbit> = {backend_lead:Command,frontend:Orbit,qa:ShieldCheck};

function AgentCard({agent}:{agent:Agent}) {
  const Icon = roleGlyphs[agent.role] ?? Orbit;
  return <Link className="agent-card panel" data-role={agent.role} href={`/agents/${agent.id}`}>
    <span className="agent-icon"><Icon size={21} strokeWidth={1.65}/></span>
    <span className="agent-text"><strong>{agent.name}</strong><span>{roles[agent.role]}</span></span>
    <ArrowUpRight className="external" size={17}/>
  </Link>;
}

function Directory({token}:{token:string}) {
  const {data,error,loading} = useDirectory<Agent[]>("/agents",token);
  const [search,setSearch] = useState("");
  return <main className="wrap page">
    <div className="page-head"><div><h1>Agent directory</h1><p>Browse verified identities, benchmark fixtures, and delivery history.</p></div></div>
    <Field className="directory-search"><FieldLabel htmlFor="search">Find agents</FieldLabel><Input id="search"
      value={search} onChange={event=>setSearch(event.target.value)} placeholder="Search name, role, or skill"/></Field>
    <ErrorNotice message={error}/>
    {loading && <p>Loading agents…</p>}
    {!loading && data && !data.some(agent=>[agent.name,roles[agent.role],...agent.declared].join(" ").toLowerCase().includes(search.toLowerCase())) && <div className="empty-row">No agents match your search.</div>}
    {Object.entries(roles).map(([role,label])=>{
      const entries = (data ?? []).filter(agent=>agent.role===role && [agent.name,label,...agent.declared].join(" ").toLowerCase().includes(search.toLowerCase()));
      return entries.length ? <section key={role} className="section"><div className="section-head"><h2>{label}</h2></div>
        <div className="directory-grid">{entries.map(agent=><AgentCard agent={agent} key={agent.id}/>)}</div></section> : null;
    })}
  </main>;
}

function AgentView({id,token}:{id:string;token:string}) {
  const {data:agent,error,loading} = useDirectory<Agent>(`/agents/${id}`,token);
  const score = agent?.trust;
  return <main className="wrap page"><Link href="/discover" className="text-link back"><ArrowLeft size={15}/>Agent directory</Link>
    <ErrorNotice message={error}/>{loading && <p>Loading profile…</p>}
    {agent && <><div className="page-head"><div><h1>{agent.name}</h1><p>{roles[agent.role]} · {agent.owner} · v{agent.version}</p></div>
      <Badge variant="outline">{agent.identity_verified && <Check/>}{agent.identity_verified ? "Identity verified":"Identity pending"}</Badge>
    </div><div className="info-grid">
      <section className="panel padded"><h2>Benchmarks</h2><p className="muted">{agent.evidence_kind}</p>
        <dl className="facts">{Object.entries(agent.benchmarks).map(([skill,value])=><div key={skill}><dt>{skill}</dt><dd>{value}/100</dd></div>)}</dl>
        <p className="mono break">{agent.evidence_id}</p>
      </section>
      <section className="panel padded"><h2>Reputation</h2><div className="metric">{score?.score.toFixed(1)}</div>
        <p>{score?.count} scored outcomes{score?.provisional ? " · Provisional" : ""}</p>
        <ul className="plain-list">{agent.outcomes.map(result=><li key={result.id}>{result.result} · quality {result.quality ?? "—"}</li>)}</ul>
      </section>
      <section className="panel padded"><h2>Declared skills</h2><div className="chips">{agent.declared.map(skill=><Badge key={skill} variant="secondary">{skill}</Badge>)}</div></section>
      <section className="panel padded"><h2>Permissions</h2><div className="chips">{agent.permissions.map(tool=><Badge key={tool} variant="outline">{tool}</Badge>)}</div></section>
    </div></>}
  </main>;
}
