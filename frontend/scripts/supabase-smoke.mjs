import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import { createClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
const api = new URL("/api/v1/", process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000");
const options = { auth: { persistSession: false, autoRefreshToken: false } };
const clients = [];

function credentials(label) {
  const email = process.env[`SUPABASE_TEST_${label}_EMAIL`];
  const password = process.env[`SUPABASE_TEST_${label}_PASSWORD`];
  assert.ok(email && password, `Missing local test account ${label}`);
  return { email, password };
}

async function signIn(label, login) {
  const supabase = createClient(url, key, options);
  clients.push(supabase);
  const { data, error } = await supabase.auth.signInWithPassword(login);
  assert.ok(!error && data.session && data.user, `Test account ${label} could not sign in`);
  await supabase.realtime.setAuth(data.session.access_token);
  return { supabase, token: data.session.access_token, id: data.user.id };
}

async function request(actor, path, body, expected = 200) {
  const headers = { Authorization: `Bearer ${actor.token}` };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["Idempotency-Key"] = randomUUID();
  }
  const response = await fetch(new URL(path, api), {
    headers,
    method: body === undefined ? "GET" : "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(15_000),
  });
  assert.equal(response.status, expected, `FastAPI returned HTTP ${response.status}, expected ${expected}`);
  return response.json();
}

async function readRows(actor, table, projectId) {
  const column = table === "projects" ? "id" : "project_id";
  const { data, error } = await actor.supabase.from(table).select("id").eq(column, projectId);
  assert.ok(!error, `Supabase Data API failed for ${table}`);
  return data;
}

async function testProject(actor, label) {
  const existing = process.env[`SUPABASE_SMOKE_PROJECT_${label}`];
  if (existing) {
    assert.match(existing, /^[0-9a-f-]{36}$/i, "Expected a test project UUID");
    const project = await request(actor, `projects/${existing}`);
    assert.equal(project.brief, `Synthetic Auth test ${label}: track expenses`, "Expected a synthetic smoke-test draft");
    return project;
  }
  return request(actor, "projects", { brief: `Synthetic Auth test ${label}: track expenses` }, 201);
}

function subscribe(actor, projectId, label, onEvent) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`Realtime channel ${label} timed out`)), 12_000);
    actor.supabase.channel(`smoke-${label}-${randomUUID()}`).on("postgres_changes", {
      event: "INSERT", schema: "public", table: "events", filter: `project_id=eq.${projectId}`,
    }, onEvent).subscribe(status => {
      if (status === "SUBSCRIBED") {
        clearTimeout(timer);
        resolve();
      } else if (status === "CHANNEL_ERROR" || status === "TIMED_OUT" || status === "CLOSED") {
        clearTimeout(timer);
        reject(new Error(`Realtime channel ${label} failed: ${status}`));
      }
    });
  });
}

async function smoke() {
  assert.ok(url && key, "Supabase public configuration is missing");
  const response = await fetch(new URL("config", api), { signal: AbortSignal.timeout(10_000) });
  assert.ok(response.ok, "AgentHive API is unavailable");
  const config = await response.json();
  assert.ok(!config.local_test_auth && !config.lab_mode && config.execution_provider === "disabled",
    "Use the Supabase-only serving profile for this test");
  const loginA = credentials("A");
  const loginB = credentials("B");
  const a = await signIn("A", loginA);
  const b = await signIn("B", loginB);
  assert.notEqual(a.id, b.id, "The test requires two different identities");
  const anonymous = createClient(url, key, options);
  for (const client of [anonymous, a.supabase, b.supabase]) {
    const { error } = await client.from("alembic_version").select("version_num").limit(1);
    assert.ok(["42501", "PGRST205"].includes(error?.code), "Migration metadata must be inaccessible via the Data API");
  }
  const agents = await request(a, "agents");
  assert.ok(Array.isArray(agents) && agents.length > 0, "The synthetic marketplace is empty");
  const one = await testProject(a, "A");
  console.log(`Synthetic project A: ${one.id}`);
  const two = await testProject(b, "B");
  console.log(`Synthetic project B: ${two.id}`);
  for (const [owner, outsider, project] of [[a, b, one], [b, a, two]]) {
    await request(owner, `projects/${project.id}`);
    await request(outsider, `projects/${project.id}`, undefined, 404);
    await request(outsider, `projects/${project.id}/events`, undefined, 404);
    for (const table of ["projects", "events"]) {
      assert.ok((await readRows(owner, table, project.id)).length > 0, `Owner cannot read ${table}`);
      assert.equal((await readRows(outsider, table, project.id)).length, 0, `Cross-owner ${table} exposed`);
    }
  }
  console.log("Auth, FastAPI, and Data API isolation passed");
  const received = new Map();
  const leaked = [];
  await Promise.all([
    subscribe(a, one.id, "owner-a", change => received.set(one.id, change.new)),
    subscribe(b, two.id, "owner-b", change => received.set(two.id, change.new)),
    subscribe(b, one.id, "cross-owner", change => leaked.push(change.new.id)),
  ]);
  const owners = [[a, one, "A"], [b, two, "B"]];
  for (const [owner, project] of owners) await request(owner, `projects/${project.id}/plan`, {});
  for (let attempt = 0; attempt < 80 && received.size < 2; attempt++) await delay(250);
  const missing = owners.filter(([, project]) => !received.has(project.id)).map(([, , label]) => label);
  assert.equal(missing.length, 0, `Realtime event missing for owner ${missing.join(", ")}`);
  await delay(1500);
  assert.equal(leaked.length, 0, "Realtime exposed another owner's event");
  for (const [owner, project] of owners) {
    const events = await request(owner, `projects/${project.id}/events?after=${project.last_sequence}`);
    assert.ok(events.some(event => event.id === received.get(project.id).id && event.kind === "plan.prepared"),
      "Sequence catch-up did not return the Realtime event");
  }
  console.log("Realtime isolation and sequence catch-up passed");
}

try {
  await smoke();
} catch (error) {
  console.error(error instanceof Error ? error.message : "Supabase smoke check failed");
  process.exitCode = 1;
} finally {
  await Promise.allSettled(clients.map(client => client.removeAllChannels()));
}
