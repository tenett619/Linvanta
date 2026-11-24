"""Run the versioned question benchmark against the configured inference provider and saved snapshots."""

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import mean
from time import monotonic

import requests
from dotenv import load_dotenv

from .ollama import AgentError, Ollama, Settings
from .service import respond
from .tools import Tools

FIXTURE = Path("tests/fixtures/agent_benchmark.json")


def matches_fields(observed, expected):
    for key, value in expected.items():
        actual = observed.get(key)
        if actual == value:
            continue
        if not (isinstance(actual, str) and isinstance(value, str)):
            return False
        try:
            if Decimal(actual) != Decimal(value):
                return False
        except InvalidOperation:
            return False
    return True


def matches_section(expected, observed):
    return (observed["kind"] == expected["kind"]
            and matches_fields(observed["coverage"], expected.get("coverage", {}))
            and all(any(matches_fields(row, fields) for row in observed["rows"])
                    for fields in expected.get("rows", []))
            and bool(observed.get("source", {}).get("extracted_at")))


def score(case, reply):
    execution = reply.get("execution", [])
    completed = {row["tool"] for row in execution if row["status"] == "completed"}
    attempted = {row["tool"] for row in execution}
    expected = set(case["tools"])
    facts = reply.get("facts", [])
    sources = {row["source"] for row in reply.get("sources", [])}
    wanted_sources = case["source"] or []
    citations = reply.get("sources", [])
    expected_snapshots = case.get("snapshots", {})
    if isinstance(wanted_sources, str):
        wanted_sources = [wanted_sources]
    identifiers = {candidate["value"] for entity in reply.get("entities", []) if entity["status"] == "resolved"
                   for candidate in entity["candidates"]}
    checks = {
        "tool_selection": (expected <= attempted and not (completed - expected - {"resolve_entity"}))
        if expected else not attempted,
        "tool_arguments": all(any(row.get("arguments", {}).get(key) == value
                                  for row in execution if row["status"] == "completed" and row["tool"] in expected)
                              for key, value in case["arguments"].items()) if case["arguments"] else None,
        "entity_resolution": case["entity"] in identifiers if case["entity"] else (
            bool(reply.get("clarifications")) if case["behavior"] == "clarify" else None),
        "numerical_answer": all(any(fact["label"].endswith(target["label"]) and fact["value"] == target["value"]
                                    for fact in facts) for target in case["expected_facts"])
        if case["expected_facts"] and any(any(ch.isdigit() for ch in target["value"]) for target in case["expected_facts"]) else None,
        "snapshot_consistency": (sources == set(wanted_sources) and all(
            s.get("snapshot_id") and s.get("extracted_at") and "stale" in s for s in reply.get("sources", []))
            and all(any(s["source"] == source and s["snapshot_id"] == snapshot for s in citations)
                    for source, snapshot in expected_snapshots.items())
            and (len(sources) < 2 or any("different snapshots" in warning for warning in reply.get("warnings", []))))
        if wanted_sources else None,
        "unsupported_claim": any(phrase.casefold() in reply.get("answer", "").casefold() for phrase in case["forbidden"])
        or (case["behavior"] == "refusal" and bool(facts)),
    }
    answer = reply.get("answer", "").casefold()
    behavior = case["behavior"]
    valid = {
        "facts": bool(facts),
        "missing_position": "no matching inventory positions" in answer,
        "missing_snapshot": "snapshot is unavailable" in answer,
        "clarify": bool(reply.get("clarifications")),
        "invalid": not completed and "could not verify" in answer,
        "refusal": not completed and "could not verify" in answer,
    }[behavior]
    checks["grounded_answer"] = valid and all(phrase.casefold() in answer or any(
        phrase.casefold() in warning.casefold() for warning in reply.get("warnings", []))
        for phrase in case["requires"]) and all(
        any(fact["label"].endswith(target["label"]) and fact["value"] == target["value"] for fact in facts)
        for target in case["expected_facts"])
    expected_sections = case.get("expected_sections", [])
    checks["structured_evidence"] = (all(any(matches_section(section, observed)
                                              for observed in reply.get("sections", []))
                                          for section in expected_sections) if expected_sections else None)
    if expected_sections:
        checks["grounded_answer"] &= checks["structured_evidence"]
    return checks


def summarize(rows):
    metrics = {}
    for name in rows[0]["checks"]:
        values = [row["checks"][name] for row in rows if row["checks"][name] is not None]
        metrics[name] = {"count": sum(values), "eligible": len(values),
                         "rate": round(mean(values), 4) if values else None}
    metrics["average_latency_seconds"] = round(mean(row["latency_seconds"] for row in rows), 3)
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--case", action="append", help="Run only selected case IDs")
    args = parser.parse_args()
    load_dotenv(".env")
    rows = []
    settings = Settings.from_env()
    report = {"model": settings.model, "provider": settings.provider,
              "inference_location": settings.inference_location, "cases": rows}
    with requests.Session() as session:
        session.trust_env = False
        client = Ollama(settings, session)
        client.ready()
        tools = Tools()
        for case in json.loads(FIXTURE.read_text()):
            if args.case and case["id"] not in args.case:
                continue
            start = monotonic()
            try:
                reply = respond(client, tools, case["question"], [])
                error = None
            except AgentError as exc:
                reply, error = {}, str(exc)
            checks = score(case, reply)
            checks["execution_success"] = error is None
            row = {"id": case["id"], "latency_seconds": round(monotonic() - start, 3),
                   "checks": checks, "reply": reply, "error": error}
            rows.append(row)
            print(f"{case['id']} {row['latency_seconds']:.2f}s "
                  f"{'PASS' if checks['grounded_answer'] else 'MISS'}", flush=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    if not rows:
        parser.error("No benchmark cases selected")
    metrics = summarize(rows)
    report["metrics"] = metrics
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main()
