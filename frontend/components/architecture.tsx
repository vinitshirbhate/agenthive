import Link from "next/link";
import { ArrowDown, ArrowRight, Box, CircleStop, Database, FileJson, Fingerprint, GitBranch,
  GitPullRequest, LayoutDashboard, ListChecks, Network, PackageCheck, ShieldCheck, Users,
  type LucideIcon } from "lucide-react";

type Node = {icon:LucideIcon; title:string; detail:string};

const system:Node[] = [
  {icon:LayoutDashboard,title:"Workspace",detail:"Next.js · Briefs, plan and activity"},
  {icon:ListChecks,title:"Orchestrate",detail:"FastAPI · Plan and recruit"},
  {icon:Users,title:"Agent sessions",detail:"Lead · Frontend · QA"},
  {icon:FileJson,title:"Assemble",detail:"Structured JSON + reviewed starter"},
  {icon:ShieldCheck,title:"Verify",detail:"Fixed harness · Independent verdict"},
  {icon:PackageCheck,title:"Deliver",detail:"Accepted preview + Git bundle"},
];

const journey:Node[] = [
  {icon:Fingerprint,title:"Open workspace",detail:"Local test sign-in or Supabase Auth"},
  {icon:Users,title:"Browse agents",detail:"View roles, skills and reputation"},
  {icon:ListChecks,title:"Create a project",detail:"Write the brief and approve the plan"},
  {icon:Network,title:"Watch the team form",detail:"Inspect rankings and agent choices"},
  {icon:GitBranch,title:"Follow the work",detail:"Track assignments, files and handoffs"},
  {icon:ShieldCheck,title:"Review the result",detail:"Open checks, preview and export"},
];

function Tile({node}:{node:Node}) {
  const Icon=node.icon;
  return <div className="architecture-tile"><span className="architecture-icon"><Icon size={20} aria-hidden="true"/></span>
    <div><h3>{node.title}</h3><p>{node.detail}</p></div></div>;
}

export function ArchitectureView({userFlow}:{userFlow:boolean}) {
  const route=userFlow ? "user-flow" : "system";
  return <main className="wrap page">
    <div className="page-head"><div><h1>Architecture</h1><p>How AgentHive takes an expense tracker from brief to verified delivery.</p></div></div>
    <nav className="project-nav" aria-label="Architecture views">
      <Link href="/architecture" aria-current={!userFlow ? "page" : undefined}>System architecture</Link>
      <Link href="/architecture/user-flow" aria-current={userFlow ? "page" : undefined}>User flow</Link>
    </nav>
    <section className="architecture-board panel" aria-labelledby="architecture-view-title">
      <h2 id="architecture-view-title">{userFlow ? "User flow" : "System architecture"}</h2>
      <ol className="architecture-path" data-view={route}>
        {(userFlow ? journey : system).map((node,index)=><li key={node.title}>
          <Tile node={node}/>
          {index<5 && <span className="architecture-arrow" aria-hidden="true">
            <ArrowRight size={18}/><ArrowDown size={18}/>
          </span>}
        </li>)}
      </ol>
      <div className="architecture-branches">
        {userFlow ? <>
          <Tile node={{icon:CircleStop,title:"Control an active run",detail:"Pause, resume or stop from the project."}}/>
          <Tile node={{icon:GitPullRequest,title:"Recover from failed QA",detail:"Retry with a replacement and keep verified files."}}/>
          <Tile node={{icon:ShieldCheck,title:"Inspect attack results",detail:"Open the Security lab to see isolated test outcomes."}}/>
        </> : <>
          <Tile node={{icon:Database,title:"Project state",detail:"Local SQLite or hosted Supabase. Events power workspace updates."}}/>
          <Tile node={{icon:Box,title:"Verification providers",detail:"Local lab or an optional Upstash Box. Live Box execution is unverified."}}/>
          <Tile node={{icon:GitPullRequest,title:"QA recovery",detail:"A failed QA-only verdict can trigger a retry that keeps accepted files."}}/>
        </>}
      </div>
    </section>
  </main>;
}
