import { createClient } from "@supabase/supabase-js";

const endpoint = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "") + "/api/v1";
const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
export const supabase = url && key ? createClient(url, key) : null;

export const roles: Record<string, string> = {backend_lead:"Backend lead", frontend:"Frontend", qa:"QA"};
export const active = ["recruiting", "running", "verifying", "paused", "pausing", "stopping"];
export const statuses: Record<string, string> = {
  draft: "Draft", planning: "Ready to confirm", recruiting: "Forming team", running: "Building",
  verifying: "Verifying", delivered: "Delivered", blocked: "Needs attention", stopping: "Stopping",
  paused: "Paused", pausing: "Pausing", stopped: "Stopped", stop_unconfirmed: "Stop unconfirmed",
  invited: "Invited", completed: "Complete", submitted: "Submitted", failed: "Failed", cancelled: "Cancelled"
};

export type Trust = {score:number; count:number; provisional:boolean};
export type Agent = {id:string; version_id:string; name:string; owner:string; role:string; version:string;
  identity_verified:boolean; declared:string[]; permissions:string[]; benchmarks:Record<string,number>;
  evidence_kind:string; evidence_id:string; trust:Trust; active:boolean;
  outcomes:{id:string;result:string;quality:number|null}[]};
export type Candidate = {id:string;agent_id:string; name:string; score?:number; exclusions:string[];
  evidence_id:string; parts?:Record<string,number>; matched:string[]; outcome_count:number};
export type Decision = {id:string; requester_id:string|null; role:string; timestamp:string; policy_version:string; capabilities:string[];
  winner_id:string|null; runner_up_id:string|null; candidates:Candidate[]; weighted_differences:Record<string,number>};
export type AcceptanceCase = {task_id:string;title:string;contains?:string|null} & (
  {kind:"http";method:string;path:string;status:number;body?:Record<string,unknown>|null;
    json_match?:{path:(string|number)[];equals:unknown}|null}
  | {kind:"cli";args:string[];exit_code:number}
  | {kind:"browser";path:string;steps:{action:"fill"|"click";label:string;value?:string}[];visible_text:string});
export type VerificationReport = {revision:number;digest:string;passed:boolean;cases:{
  task_id:string;title:string;passed:boolean;error:string|null;
  assertions:{label:string;expected:unknown;observed?:unknown;path?:(string|number)[];passed:boolean}[];
}[]};
export type WebPlan = {title:string; deliverable:string; runtime:string; reason:string|null;acceptance?:AcceptanceCase[];
  tasks:{id:string; title:string; outcome:string; role:string; skills:string[]; depends_on:string[]; checks:string[]}[]};
export type SourceDraft = {digest:string; plan_revision:number; entry:string; runtime:string; startup_checked?:boolean; functional_checked?:boolean; check_kind?:"http"|"command_exit";
  files:{path:string; task_id:string; sha256:string}[]};
export type BuildCandidate = {id:string;version_id:string;version:string;name:string;matched:string[];score:number;
  role_score:number;reputation:number;evidence:string;available:boolean};
export type BuildTask = {title:string;role:keyof typeof roles;depends_on:string[];status:string;message?:string;
  agent?:BuildCandidate;candidates?:BuildCandidate[];inputs?:{task_id:string;digest:string}[];
  output?:{digest:string;files:string[]}};
export type BuildRun = {id:string; revision:number; status:"queued"|"running"|"cleaning"|"succeeded"|"failed"|"cancelled";
  stage:string|null; cancel_requested:boolean; message:string|null; source_digest:string|null;tasks?:Record<string,BuildTask>;
  verification?:VerificationReport|null};
export type WebPreview = {id:string;digest:string;status:"queued"|"starting"|"ready"|"cleaning"|"expired"|"failed";
  expires_at:number;message:string|null};
export type Project = {web_planning_enabled?:boolean; local_web_build_enabled?:boolean; local_codex_planning?:boolean; execution_enabled?:boolean; build_profiles?:string[]; draft_profiles?:string[]; id:string; brief:string; status:string; revision:number; mode:string; accepted_commit:string|null; last_sequence:number; build_run?:BuildRun|null;web_preview?:WebPreview|null;
  created_at:string; spec:{supported?:boolean; goal?:string; currency?:string; users?:string; storage?:string; web_plan?:WebPlan; approved_revision?:number; source_draft?:SourceDraft;
  categories?:string[]; acceptance?:string[]}; decisions?:Decision[]; team?:{id:string;role:string;name:string;
  status:string;agent_id:string;attempt:number;decision_id:string;task_id:string}[];
  workflow?:{role:string;title:string;depends_on:string[]}[];workflow_recorded?:boolean;
  artifacts?:{id:string;file:string;digest:string;revision:number;assignment_id:string}[]};
export type Check = {operation:string;input:Record<string,unknown>;expected:Record<string,unknown>;
  observed:Record<string,unknown>;passed:boolean};
export type Case = {id:string;passed:boolean;checks:Check[]};
export type LogEvent = {id:string; seq:number; channel:string;kind:string;assignment_id:string|null;created_at:string;
  payload:{name?:string; role?:string; body?:string; file?:string; reason?:string; decision_id?:string;
  revision?:number; evidence?:{passed:boolean;hidden:Case[];submitted:Case[];mutation:Case[];mutant_detected:boolean;
  dashboard_bound:boolean;verdicts:Record<string,boolean|null>}; [key:string]:unknown}};
export type Report = {run_id:string;scenario:string;attempt:string;expected:string;result:string;recovery:string;
  observed:Record<string,unknown>;before:Record<string,Trust>;after:Record<string,Trust>;evidence_id:string;limitations:string};
export type Runtime = {local_test_auth:boolean; mode:string; lab_mode:boolean; execution_provider:string};

export async function api<T>(path:string, token:string, options:RequestInit = {}):Promise<T> {
  const result = await response(path, token, options);
  return (result.status === 204 ? undefined : await result.json()) as T;
}

export async function response(path:string, token:string, options:RequestInit = {}) {
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  if (options.method && options.method !== "GET" && !headers.has("Idempotency-Key")) {
    headers.set("Idempotency-Key", globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2));
  }
  if (options.body) headers.set("Content-Type", "application/json");
  const result = await fetch(endpoint + path, {...options, headers, cache:"no-store"});
  if (!result.ok) {
    const error = await result.json().catch(() => null);
    throw new Error(error?.message ?? "The workspace service is unavailable");
  }
  return result;
}

export const post = (body:unknown = {}):RequestInit => ({method:"POST",body:JSON.stringify(body)});
