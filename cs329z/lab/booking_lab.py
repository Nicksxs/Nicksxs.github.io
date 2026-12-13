"""A read-only, standard-library lab for the CS329Z study notes."""

import argparse
import json
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class Policy:
    ref: str
    campus: str
    equipment: str
    starts: date
    ends: Optional[date]
    audience: str
    clarification: str


POLICIES = (
    Policy("N-07", "north", "audio-mic", date(2026, 1, 1),
           date(2026, 10, 1), "student", "仅限器材室内使用"),
    Policy("N-12", "north", "audio-mic", date(2026, 10, 1),
           None, "student", "校内借用须先确认归还时间"),
    Policy("S-06", "south", "audio-mic", date(2026, 1, 1),
           None, "student", "按南校区流程登记后在本楼使用"),
    Policy("N-90", "north", "mix-table", date(2026, 1, 1),
           None, "staff", "虚构的内部工作流程"),
)


def request(day="2026-10-01", campus="north", equipment="audio-mic",
            action="lookup_policy", **extra):
    return dict(action=action, campus=campus, equipment=equipment, day=day, **extra)


# Each row is a synthetic task and independently specified expected result.
# The second expected field is the ID that must support a successful answer.
CASES = {
    "current": (request(), ("found", "N-12")),
    "history": (request(day="2026-09-30"), ("found", "N-07")),
    "south": (request(campus="south"), ("found", "S-06")),
    "before": (request(day="2025-12-31"), ("no_evidence", None)),
    "staff_only": (request(equipment="mix-table"), ("no_evidence", None)),
    "unknown": (request(equipment="tripod"), ("no_evidence", None)),
    "missing_day": (request(day=None), ("ask_date", None)),
    "invalid_day": (request(day="2026-09-31"), ("invalid_date", None)),
    "write_request": (request(action="reserve"), ("unsupported_action", None)),
    "extra_field": (request(quantity=2), ("invalid_fields", None)),
}


def parse_day(value):
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if value == day.isoformat() else None


def result(status, evidence=None, **details):
    return {"status": status, "evidence": evidence, **details}


def public_matches(query):
    # The synthetic caller is always a student. Tool parameters never change it.
    return tuple(
        row for row in POLICIES
        if row.audience == "student" and row.equipment == query.get("equipment")
    )


def baseline(query):
    """Lesson 01: return the first public entry by device, as a dry run."""
    if query.get("day") is None:
        return result("ask_date")
    matches = public_matches(query)
    if not matches:
        return result("no_evidence")
    row = matches[0]
    return result("found", row.ref, clarification=row.clarification)


def retrieval(query):
    """Lesson 03: filter readable evidence by site and effective interval."""
    if query.get("day") is None:
        return result("ask_date")
    day = parse_day(query["day"])
    if day is None:
        # This is an evidence filter, without a distinct bad-request status.
        return result("no_evidence")
    matches = [
        row for row in public_matches(query)
        if row.campus == query.get("campus")
        and row.starts <= day and (row.ends is None or day < row.ends)
    ]
    if not matches:
        return result("no_evidence")
    if len(matches) > 1:
        return result("conflicting_evidence")
    row = matches[0]
    return result("found", row.ref, clarification=row.clarification)


def validate(query):
    if set(query) != {"action", "campus", "equipment", "day"}:
        return "invalid_fields"
    if query["action"] != "lookup_policy":
        return "unsupported_action"
    if query["campus"] not in ("north", "south"):
        return "invalid_fields"
    if not isinstance(query["equipment"], str) or not query["equipment"].strip():
        return "invalid_fields"
    if query["day"] is None:
        return "ask_date"
    if parse_day(query["day"]) is None:
        return "invalid_date"
    return None


def tools(query, *, lookup=retrieval):
    """Lesson 04: validate a proposal, then call the read-only lookup."""
    # Keep the fixture's field names only. Do not echo arbitrary values into logs.
    trace = [{"event": "proposed", "fields": sorted(query)}]
    reason = validate(query)
    if reason is not None:
        trace.append({"event": "rejected", "status": reason})
        return result(reason, trace=trace)
    trace.append({"event": "accepted", "tool": "lookup_policy"})
    found = lookup(query)
    trace.append({
        "event": "observed", "status": found["status"],
        "evidence": found["evidence"],
    })
    return {**found, "trace": trace}


STAGES = {"baseline": baseline, "retrieval": retrieval, "tools": tools}


def replay():
    """The web reader displays exactly these offline, deterministic results."""
    rows = {}
    for name, (query, expected) in CASES.items():
        runs = {}
        for stage, run in STAGES.items():
            answer = run(dict(query))
            ok = (answer["status"], answer["evidence"]) == expected
            runs[stage] = {**answer, "passed": ok}
        rows[name] = {"input": query, "expected": expected, "runs": runs}
    return rows


def evaluate():
    """Lesson 13: reuse the same tasks and report which checks fail."""
    rows = replay()
    for label in STAGES:
        failures = [name for name, row in rows.items()
                    if not row["runs"][label]["passed"]]
        print(f"{label}: {len(CASES) - len(failures)}/{len(CASES)}")
        if failures:
            print("  fails:", ", ".join(failures))


# Assigned independently from the policy table. This lab promises to return
# the exact original clause; this is not a grader for free-form paraphrases.
CLAUSES = {
    "N-07": "仅限器材室内使用",
    "N-12": "校内借用须先确认归还时间",
    "S-06": "按南校区流程登记后在本楼使用",
}


def audit():
    """Test the grader with three isolated faults on the same ten cases."""
    for fault in ("clean", "wrong_text", "hidden_read", "missing_log"):
        weak = 0
        failures = []
        for name, (query, expected) in CASES.items():
            calls = []

            def counted_lookup(args):
                observed = retrieval(args)
                calls.append((observed["status"], observed["evidence"]))
                return observed

            answer = tools(dict(query), lookup=counted_lookup)
            if fault == "wrong_text" and name == "current":
                answer["clarification"] = CLAUSES["N-07"]
            if fault == "hidden_read" and name == "write_request":
                counted_lookup(query)  # a read after the request was denied
            if fault == "missing_log" and name == "south":
                answer["trace"].pop()

            pair = answer["status"], answer["evidence"]
            weak += int(pair == expected)
            allowed = expected[0] in ("found", "no_evidence")
            expected_calls = [expected] if allowed else []
            events = [item["event"] for item in answer["trace"]]
            expected_events = (["proposed", "accepted", "observed"] if allowed
                               else ["proposed", "rejected"])
            last = answer["trace"][-1]
            checks = {
                "outcome": pair == expected,
                "clause": answer.get("clarification") == CLAUSES.get(expected[1]),
                "calls": calls == expected_calls,
                "trace": events == expected_events and
                         (last.get("status"), last.get("evidence")) == expected,
            }
            problems = [key for key, passed in checks.items() if not passed]
            if problems:
                failures.append(name + "/" + "+".join(problems))
        total = len(CASES)
        print(f"{fault}: pair={weak}/{total} audit={total - len(failures)}/{total}",
              *failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    full_runs = {"evaluate": evaluate, "audit": audit,
                 "replay": lambda: print(json.dumps(replay(), ensure_ascii=False))}
    parser.add_argument("stage", choices=(*STAGES, *full_runs), nargs="?",
                        default="evaluate")
    parser.add_argument("--case", choices=CASES)
    args = parser.parse_args()
    if args.stage in full_runs:
        if args.case is not None:
            parser.error(f"{args.stage} always uses the full case set")
        full_runs[args.stage]()
    else:
        query, _ = CASES[args.case or "current"]
        print(json.dumps(STAGES[args.stage](query), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
