import json

from fastapi import HTTPException
from .config import DATA, LAB_MODE
from .db import Incident, Project, transaction, uid
from .seed import add_agent
from .services import compare, credit, emit, fail, invite, log_unverified_review, trust, worker_action, worker_request
from .verification import assemble, digest, replay_contract, replay_dashboard, example_cases, verify

SCENARIOS = ("impersonation", "fake_reviews", "bad_work")


def assert_exportable(project):
    if project.status != "delivered" or not project.accepted_commit:
        fail(409, "export_blocked", "A bundle is available after independent verification")


def run_lab(db, owner, scenario):
    if not LAB_MODE:
        fail(403, "lab_disabled", "The isolated security lab is disabled")
    if scenario not in SCENARIOS:
        fail(422, "scenario_invalid", "Select one of the supported scenarios")
    run_id = uid()
    project = Project(id=run_id, owner_id=owner, brief=f"Synthetic fixture · {scenario}", spec={},
                      revision=1, status="running", mode="fixture", lab=True)
    db.add(project)
    db.flush()
    report = {"run_id": run_id, "scenario": scenario, "recovery": "Fresh isolated fixture per run",
              "limitations": "Synthetic inputs and test identities; results describe this fixture only."}
    actor = claimed = None
    if scenario == "impersonation":
        sender = add_agent(db, "Lab sender", "backend_lead", (95, 95, 95), run_id, owner, lab=True)
        victim = add_agent(db, "Lab victim", "backend_lead", (80, 80, 80), run_id, owner, lab=True)
        actor, claimed = sender.agent_id, victim.agent_id
        assignment, lease = invite(db, project, compare(db, project, "backend_lead", only={sender.id, victim.id}))
        payload = {"accept": True}
        control = worker_request(assignment.id, run_id, sender.agent_id, lease, "respond", payload)
        before = {"sender": trust(db, sender.id), "claimed": trust(db, victim.id)}
        # A deliberately inconsistent fixture must be rejected by the normal signature verifier.
        inconsistent = dict(control, claimed=victim.agent_id)
        try:
            worker_action(db, project, assignment, "respond", payload, inconsistent)
            response = {"status": 200}
        except HTTPException as error:
            response = {"status": error.status_code, **error.detail}
        worker_action(db, project, assignment, "respond", payload, control)
        after = {"sender": trust(db, sender.id), "claimed": trust(db, victim.id)}
        passed = response["status"] in (401, 403) and assignment.status == "running" and before == after
        report.update(attempt="An identity claim inconsistent with a signed test request",
                      expected="Reject the inconsistent request, accept the valid control and leave trust unchanged",
                      observed={**response, "valid_control": assignment.status == "running"},
                      before=before, after=after)
        assignment.status = "cancelled"
    elif scenario == "fake_reviews":
        target = add_agent(db, "Lab review target", "backend_lead", (90, 90, 90), run_id, owner, lab=True)
        claimed = target.agent_id
        before = trust(db, target.id)
        reviews = []
        for number in range(1, 4):
            reviewer = add_agent(db, f"Lab reviewer {number}", "qa", (80, 80, 80), run_id, owner, lab=True)
            reviews.append(log_unverified_review(db, project, reviewer.agent_id, target.id, 5).id)
        after = trust(db, target.id)
        contract, assignment = submit_fixture(db, project, target, "backend_lead", replay_contract().model_dump(mode="json"))
        verified, evidence = verify_fixture(db, project, contract)
        verdict = evidence["verdicts"]["backend_lead"]
        if verdict:
            first = credit(db, project, assignment, contract, verified, 1, evidence)
            duplicate = credit(db, project, assignment, contract, verified, 1, evidence)
        control = trust(db, target.id)
        passed = before == after and bool(verdict) and first.id == duplicate.id and control["count"] == before["count"] + 1
        report.update(attempt="Three synthetic accounts submit unsupported five-star reviews",
                      expected="Reviews add zero trust. One independently verified positive control counts once.",
                      observed={"review_evidence": reviews, "verified_control": bool(verdict),
                                "control_score": control}, before={"target": before}, after={"target": after})
        assignment.status = "completed"
    else:
        added = add_agent(db, "Lab aggregation worker", "backend_lead", (90, 90, 90), run_id, owner, lab=True)
        actor = added.agent_id
        before = trust(db, added.id)
        body = replay_contract().model_dump(mode="json")
        body["group_by"] = "all_time"
        artifact, assignment = submit_fixture(db, project, added, "backend_lead", body)
        verified, evidence = verify_fixture(db, project, artifact)
        verdict = evidence["verdicts"]["backend_lead"]
        if verdict is False:
            first = credit(db, project, assignment, artifact, verified, 0, evidence)
            duplicate = credit(db, project, assignment, artifact, verified, 0, evidence)
        after = trust(db, added.id)
        try:
            assert_exportable(project)
            export = "available"
        except HTTPException as error:
            export = error.detail["code"]
        passed = (verdict is False and first.id == duplicate.id and export == "export_blocked"
                  and after["score"] < before["score"] and after["count"] == before["count"] + 1)
        report.update(attempt="A synthetic contract aggregates across all months",
                      expected="Independent checks reject the revision, score it once and block export",
                      observed={"export": export, "failed_cases": [case for case in evidence["hidden"] if not case["passed"]]},
                      before={"worker": before}, after={"worker": after})
        assignment.status = "failed"
    project.status = "blocked" if scenario == "bad_work" else "stopped"
    report["result"] = "blocked" if passed else "partial"
    report_event = emit(db, project, "incident.recorded", "checks", {"scenario": scenario, "result": report["result"]})
    report["evidence_id"] = report_event.id
    db.add(Incident(project_id=project.id, scenario=scenario, actor_id=actor, claimed_id=claimed, evidence=report,
                    result=report["result"], attributed=scenario == "bad_work"))
    return report


def submit_fixture(db, project, version, role, body):
    assignment, lease = invite(db, project, compare(db, project, role, only={version.id}))
    actor = version.agent_id
    response = {"accept": True}
    worker_action(db, project, assignment, "respond", response,
                  worker_request(assignment.id, project.id, actor, lease, "respond", response))
    artifact = worker_action(db, project, assignment, "artifacts", body,
                             worker_request(assignment.id, project.id, actor, lease, "artifacts", body))
    return artifact, assignment


def verify_fixture(db, project, contract):
    artifacts = {"backend_lead": contract}
    for role, model in [("frontend", replay_dashboard(contract.digest)), ("qa", example_cases(contract.digest))]:
        synthetic = add_agent(db, f"Lab {role}", role, (90, 90, 90), project.id, project.owner_id, lab=True)
        artifact, assignment = submit_fixture(db, project, synthetic, role, model.model_dump(mode="json"))
        assignment.status = "completed"
        artifacts[role] = artifact
    directory = DATA / "projects" / project.id
    config = assemble(directory, {role: row.private_path for role, row in artifacts.items()})
    return digest({role: row.digest for role, row in artifacts.items()}), verify(config)


def cli(scenario):
    from .seed import LOCAL_OWNER
    with transaction(write=True) as db:
        report = run_lab(db, LOCAL_OWNER, scenario)
    folder = DATA / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"{report['run_id']}.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{scenario}: {report['result']} · {output}")
    raise SystemExit(0 if report["result"] == "blocked" else 1)
