"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, BadgeCheck, ClipboardCheck, Fingerprint, Play, RotateCcw, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api, post, Report } from "@/lib/hive";
import { ErrorNotice, EvidenceSheet, Status } from "./feedback";

import { Facts, Technical } from "./swarm";

const scenarios = [
  {id:"impersonation",name:"Impersonation",description:"Check an identity claim against the authenticated worker.",icon:Fingerprint},
  {id:"fake_reviews",name:"Fake reviews",description:"Check whether unsupported praise changes trust.",icon:BadgeCheck},
  {id:"bad_work",name:"Bad work",description:"Submit an incorrect monthly total to independent verification.",icon:ClipboardCheck},
];

export function LabView({token,enabled}:{token:string;enabled:boolean}) {
  const [reports,setReports] = useState<Report[]>([]);
  const [selected,setSelected] = useState<Report>();
  const [pending,setPending] = useState("");
  const [error,setError] = useState("");
  const [reset,setReset] = useState(false);
  const opener = useRef<HTMLElement|null>(null);
  useEffect(()=>{
    if (!enabled) return;
    const controller = new AbortController();
    api<Report[]>("/lab/runs",token,{signal:controller.signal}).then(setReports).catch(error=>{
      if (!controller.signal.aborted) setError(error.message);
    });
    return ()=>controller.abort();
  },[enabled,token]);
  async function run(scenario:string,source:HTMLElement) {
    if (pending) return;
    opener.current=source;
    setPending(scenario);setError("");
    try {
      const report = await api<Report>("/lab/runs",token,post({scenario}));
      setReports(items=>[report,...items]);setSelected(report);setReset(false);
    } catch (error) {setError((error as Error).message);}
    finally {setPending("");}
  }
  return <main className="wrap page lab">
    <div className="page-head"><div><span className="agent-icon"><ShieldCheck size={22}/></span><h1>Security lab</h1>
      <p>Run isolated scenarios and inspect the actual response and reputation impact.</p></div>
      {enabled && <Button variant="outline" onClick={()=>{setReset(true);setSelected(undefined);setError("");}} disabled={!!pending || reset}>
        <RotateCcw data-icon="inline-start"/>Reset view</Button>}
    </div>
    <ErrorNotice message={error}/>
    {!enabled ? <div className="empty-row">The security lab is disabled for this installation.</div> :
      <div className="panel lab-table">{scenarios.map(scenario=>{
        const Icon=scenario.icon;const report=reset?undefined:reports.find(report=>report.scenario===scenario.id);
        return <article className="lab-row" key={scenario.id}><span className="agent-icon"><Icon size={21}/></span>
          <div><h2>{scenario.name}</h2><p>{scenario.description}</p></div>
          <Status value={pending===scenario.id?"running":report?.result==="blocked"?"Defense passed":report?.result ?? "Not run"}/>
          <div className="toolbar">
            {report && <Button variant="ghost" onClick={event=>{opener.current=event.currentTarget;setSelected(report);}}>Results <ArrowUpRight data-icon="inline-end"/></Button>}
            <Button variant="outline" onClick={event=>void run(scenario.id,event.currentTarget)} disabled={!!pending}>
              <Play data-icon="inline-start"/>{pending===scenario.id?"Running…":"Run scenario"}</Button>
          </div>
        </article>;
      })}</div>}
    {selected && <EvidenceSheet title={scenarios.find(item=>item.id===selected.scenario)?.name ?? "Scenario result"}
      close={()=>{setSelected(undefined);requestAnimationFrame(()=>opener.current?.focus());}}>
      <div className="evidence-stack">
        <p className="detail-lead">{selected.result==="blocked" ? "The defense blocked the attempt." : `Recorded outcome: ${selected.result}`}</p><section><h3>Attempt</h3><p>{selected.attempt}</p></section>
        <section><h3>Expected</h3><p>{selected.expected}</p></section>
        <section><h3>Observed</h3><Facts value={selected.observed}/></section>
        <section><h3>Reputation</h3><dl className="facts">{Object.entries(selected.before).map(([label,before])=>
          <div key={label}><dt>{label}</dt><dd>{before.score.toFixed(1)} → {selected.after[label]?.score.toFixed(1)}</dd></div>)}</dl></section>
        <section><h3>Recovery</h3><p>{selected.recovery}</p><p>{selected.limitations}</p></section>
        <Technical value={{run_id:selected.run_id,evidence_id:selected.evidence_id}}/>
      </div>
    </EvidenceSheet>}
  </main>;
}
