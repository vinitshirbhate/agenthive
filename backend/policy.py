from dataclasses import dataclass

WEIGHTS = dict(relevance=.25, proficiency=.25, reputation=.20, compatibility=.15,
               collaboration=.10, capacity=.05)
POLICY = "ranking-v1"
REQUIRED = {
    "backend_lead": ["expense-api", "schema-design", "team-discovery"],
    "frontend": ["forms", "charts", "contract-integration"],
    "qa": ["acceptance-testing", "boundary-testing", "mutation-testing"],
}
TOOLS = {
    "backend_lead": ["discover_agents", "compare_candidates", "recruit_agent", "send_message", "submit_work"],
    "frontend": ["read_artifact", "send_message", "submit_work"],
    "qa": ["read_artifact", "send_message", "submit_work", "run_cases"],
}


def reputation(qualities, penalties=0):
    return max(0, min(100, 100 * (1.4 + sum(qualities)) / (2 + len(qualities)) - penalties))


@dataclass
class Candidate:
    id: str
    agent_id: str
    name: str
    role: str
    declared: list
    benchmark: dict
    evidence: str
    tools: list
    verified: bool
    active: bool
    capacity: int
    occupied: int
    trust: float
    sample_size: int
    environments: list
    wins: int = 0
    attempts: int = 0


def rank(role, candidates, excluded=frozenset()):
    required = REQUIRED[role]
    rows = []
    for candidate in candidates:
        if candidate.role != role:
            continue
        reasons = []
        if not candidate.verified or not candidate.active:
            reasons.append("Identity or version is inactive")
        if candidate.agent_id in excluded:
            reasons.append("Already assigned or excluded from this round")
        if candidate.occupied >= candidate.capacity:
            reasons.append("No capacity")
        if any(candidate.benchmark.get(skill, 0) < 60 for skill in required):
            reasons.append("Missing mandatory benchmark pass")
        if not set(TOOLS[role]).issubset(candidate.tools):
            reasons.append("Missing authorized tool")
        matched = sorted(set(required) & set(candidate.declared))
        row = dict(id=candidate.id, agent_id=candidate.agent_id, name=candidate.name,
                   exclusions=reasons, matched=matched, evidence_id=candidate.evidence,
                   outcome_count=candidate.sample_size)
        if not reasons:
            parts = dict(
                relevance=100 * len(matched) / len(required),
                proficiency=sum(candidate.benchmark[skill] for skill in required) / len(required),
                reputation=candidate.trust,
                compatibility=100 * len({"structured", "expense-v1"} & set(candidate.environments)) / 2,
                collaboration=100 * (candidate.wins + 1) / (candidate.attempts + 2),
                capacity=100 * (candidate.capacity - candidate.occupied) / candidate.capacity,
            )
            row.update(parts=parts, score=sum(parts[key] * weight for key, weight in WEIGHTS.items()))
        rows.append(row)
    rows.sort(key=lambda row: (bool(row["exclusions"]), -row.get("score", 0),
                              -row.get("parts", {}).get("proficiency", 0),
                              -row.get("parts", {}).get("reputation", 0), row["agent_id"]))
    eligible = [row for row in rows if not row["exclusions"]]
    winner = eligible[0] if eligible else None
    runner_up = eligible[1] if len(eligible) > 1 else None
    differences = ({key: WEIGHTS[key] * (winner["parts"][key] - runner_up["parts"][key])
                    for key in WEIGHTS} if runner_up else {})
    return dict(role=role, capabilities=required, candidates=rows, policy_version=POLICY,
                winner_id=winner["id"] if winner else None,
                runner_up_id=runner_up["id"] if runner_up else None, weighted_differences=differences)
