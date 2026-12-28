"use client";

import { FileCode2 } from "lucide-react";
import { Case, Decision, LogEvent, Project, roles } from "@/lib/hive";
import { Status } from "./feedback";

type FileAction = (id:string, name:string, source:HTMLElement)=>void;
const fieldLabel = (key:string)=>key.replaceAll("_"," ").replace(/^./, char=>char.toUpperCase());

export function Facts({value}:{value:unknown}) {
  if (value == null) return <span className="muted">Unspecified</span>;
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  if (Array.isArray(value)) return value.length ? <ul className="fact-list">{value.map((item,index)=><li key={index}><Facts value={item}/></li>)}</ul> : <span>None</span>;
  if (typeof value === "object") return <dl className="readout">{Object.entries(value).map(([key,item])=>
    <div key={key}><dt>{fieldLabel(key)}</dt><dd><Facts value={item}/></dd></div>)}</dl>;
  return <span>{String(value)}</span>;
}

export function Technical({value}:{value:unknown}) {
  return <details className="technical"><summary>Technical details</summary><pre>{JSON.stringify(value,null,2)}</pre></details>;
}

function CaseList({title,cases}:{title:string;cases:Case[]}) {
  return <section><h3>{title}</h3>{cases.map(item=><details className="case-row" key={item.id}>
    <summary>{fieldLabel(item.id)} <Status value={item.passed?"passed":"failed"}/></summary>
    {item.checks.map((check,index)=><div className="case-step" key={index}><strong>{fieldLabel(check.operation)}</strong>
      <Facts value={{input:check.input,expected:check.expected,observed:check.observed}}/></div>)}
  </details>)}</section>;
}

function FileButton({artifact,file}:{artifact:NonNullable<Project["artifacts"]>[number];file:FileAction}) {
  return <button className="file-link" onClick={e=>file(artifact.id,artifact.file,e.currentTarget)}><FileCode2 size={14}/>{artifact.file} · r{artifact.revision}</button>;
}

export function eventSummary(event:LogEvent, project:Project) {
  const p=event.payload;
  const actor=project.team?.find(a=>a.id===event.assignment_id)?.name ?? p.name;
  const recipient=project.team?.find(a=>a.id===p.recipient)?.name;
  const artifact=project.artifacts?.find(a=>a.id===(p.artifact_id ?? p.input_artifact_id));
  switch(event.kind) {
    case "agent.invited": return `${actor} received an invitation for the ${roles[p.role ?? ""]} task.`;
    case "agent.joined": return `${actor} accepted the ${roles[p.role ?? ""]} task.`;
    case "agent.declined": return `${actor} declined the ${roles[p.role ?? ""]} invitation.`;
    case "plan.prepared": return p.supported ? `Revision ${p.revision} is ready for approval.` : "The brief needs a supported expense-tracker goal.";
    case "recruitment.started": return `Recruitment opened for revision ${p.revision}.`;
    case "project.running": return `${p.count} contributors joined this ${p.mode} run.`;
    case "project.delivered": return "The verified revision is ready for preview and export.";
    case "message.sent": return `${actor ?? "Operator"} → ${recipient ?? (p.recipient ? "Assigned worker" : "Team")}${artifact ? " · "+artifact.file : ""}`;
    case "task.started": return `${actor ?? "Worker"} started work${artifact ? " using "+artifact.file : ""}.`;
    case "artifact.submitted": return `${actor} submitted ${p.file} for verification.`;
    case "decision.recorded": {
      const decision=project.decisions?.find(d=>d.id===p.decision_id);
      const candidate=decision?.candidates.find(c=>c.id===decision.winner_id);
      const requester=project.team?.find(a=>a.agent_id===decision?.requester_id)?.name ?? "Orchestrator";
      return `${requester} compared ${p.candidate_count} candidates for ${roles[p.role ?? ""] ?? "this task"}.${candidate ? " "+candidate.name+" ranked first." : ""}`;
    }
    case "trust.updated": return `${actor ?? "Contributor"} received a reputation update after independent verification.`;
    case "check.failed": return "Verification blocked delivery. Expand a case to compare expected and observed results.";
    case "check.passed": return "The integrated revision passed independent verification.";
    case "verification.started": return `The independent verifier is checking revision ${p.revision}.`;
    case "repair.started": return "A replacement is preparing new work using the retained files.";
    default: return p.reason ?? p.body ?? [actor,roles[p.role ?? ""],p.revision && "Revision "+p.revision].filter(Boolean).join(" · ");
  }
}

export function EventEvidence({event,project,file}:{event:LogEvent;project:Project;file:FileAction}) {
  const p=event.payload, evidence=p.evidence;
  const preserved=p.preserved_artifacts && typeof p.preserved_artifacts==="object" ? Object.values(p.preserved_artifacts) : [];
  const inputs=p.inputs && typeof p.inputs==="object" ? Object.values(p.inputs) : [];
  const files=project.artifacts?.filter(a=>[p.artifact_id,p.input_artifact_id,...preserved,...inputs].includes(a.id));
  return <div className="evidence-stack"><p className="detail-lead">{eventSummary(event,project)}</p>
    <small className="muted">{new Date(event.created_at).toLocaleString()} · Update {event.seq}</small>
    {event.kind==="message.sent" && <blockquote>{p.body}</blockquote>}
    {files?.map(a=><FileButton artifact={a} file={file} key={a.id}/>)}
    {event.kind==="trust.updated" && <section><h3>Reputation change</h3><Facts value={{before:p.before,after:p.after}}/></section>}
    {evidence && <><section><h3>Contributor verdicts</h3><dl className="readout">{Object.entries(evidence.verdicts).map(([role,result])=>
      <div key={role}><dt>{roles[role]}</dt><dd><Status value={result===null?"undetermined":result?"passed":"failed"}/></dd></div>)}</dl></section>
      <CaseList title="Independent checks" cases={evidence.hidden}/><CaseList title="Submitted QA cases" cases={evidence.submitted}/>
      <section><h3>Incorrect-total fixture</h3><p>{evidence.mutant_detected?"QA detected the incorrect total.":"QA did not detect the incorrect total."}</p>
      <CaseList title="Fixture results" cases={evidence.mutation}/></section></>}
    {event.kind==="project.delivered" && <Facts value={{accepted_commit:p.commit}}/>}
    <Technical value={p}/></div>;
}

export function Workflow({project,events,compare,file,inspect,preview=false}:{project:Project;events:LogEvent[];file:FileAction;
  compare:(d:Decision,source:HTMLElement)=>void;inspect:(e:LogEvent,source:HTMLElement)=>void;preview?:boolean}) {
  const steps=project.workflow ?? [];
  if (!steps.length) return null;
  const start=events.findLast(e=>e.kind==="recruitment.started")?.seq ?? 0;
  const check=events.findLast(e=>e.seq>start && ["check.passed","check.failed"].includes(e.kind));
  return <section className="workflow panel" aria-label="Orchestrator plan"><header><h2>Orchestrator plan</h2>
    <p>{project.workflow_recorded ? "Expense tracker workflow" : "Standard expense workflow inferred for this earlier project"} · Revision {project.revision}</p></header>
    <ol>{steps.map(step=>{
      const attempts=project.team?.filter(a=>a.role===step.role) ?? [];
      const current=attempts.at(-1);
      const output=project.artifacts?.find(a=>a.assignment_id===current?.id);
      const decision=project.decisions?.find(d=>d.id===current?.decision_id);
      const verify=step.role==="verification";
      const work=events.findLast(e=>e.assignment_id===current?.id && e.kind==="task.started");
      const status=verify ? (check ? check.kind==="check.passed"?"passed":"failed" : project.status==="verifying"?"verifying":"waiting") :
        current?.status==="running" && !work ? "assigned" : current?.status ?? "unassigned";
      const transfers=events.filter(e=>e.assignment_id===current?.id && e.kind==="message.sent" && e.payload.artifact_id);
      const verification=verify && events.findLast(e=>e.seq>start && e.kind==="verification.started");
      const input=project.artifacts?.find(a=>a.id===work?.payload.input_artifact_id);
      return <li key={step.role}><div className="spread"><h3>{step.title}</h3>{!preview && <Status value={status}/>}</div>
        <p>{verify ? "Independent verifier" : current?.name ?? roles[step.role]}{current && " · "+roles[step.role]}</p>
        {step.depends_on.length>0 && <small>Needs {step.depends_on.map(r=>steps.find(s=>s.role===r)?.title ?? r).join(" + ")}</small>}
        {decision && <button className="subtle-link" onClick={e=>compare(decision,e.currentTarget)}>Why {current?.name}?</button>}
        {input && <div><small>Received from {project.team?.find(a=>a.id===input.assignment_id)?.name ?? "contributor"}</small><FileButton artifact={input} file={file}/></div>}
        {output && <small>Submitted file</small>}
        {output && <FileButton artifact={output} file={file}/>}
        {transfers.map(t=><button key={t.id} className="subtle-link" onClick={e=>inspect(t,e.currentTarget)}>Sent to {project.team?.find(a=>a.id===t.payload.recipient)?.name ?? "worker"}</button>)}
        {check && verify && <button className="subtle-link" onClick={e=>inspect(check,e.currentTarget)}>Inspect verdict</button>}
        {verification && verification.payload.inputs != null && <button className="subtle-link" onClick={e=>inspect(verification,e.currentTarget)}>View verification inputs</button>}
        {attempts.length>1 && <details><summary>{attempts.length} assignment attempts</summary>{attempts.map(a=>{
          const round=project.decisions?.find(d=>d.id===a.decision_id);
          return <div key={a.id}><div className="spread"><span>{a.attempt}. {a.name}</span><Status value={a.status}/></div>
            {round && <button className="subtle-link" onClick={e=>compare(round,e.currentTarget)}>View selection</button>}
            {project.artifacts?.filter(f=>f.assignment_id===a.id).map(f=><FileButton key={f.id} artifact={f} file={file}/>)}</div>;
        })}</details>}
      </li>;
    })}</ol></section>;
}
