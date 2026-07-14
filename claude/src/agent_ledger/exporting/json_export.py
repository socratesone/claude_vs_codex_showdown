"""Nested JSON export: the lossless format. Costs stay strings so Decimals survive."""
from __future__ import annotations

import json

from agent_ledger.domain.models import Artifact, Evaluation, Note, RunBundle
from agent_ledger.domain.stats import eval_average
from agent_ledger.exporting.serialize import cost_text, duration_seconds, iso


def export_json(bundles: list[RunBundle]) -> str:
    return json.dumps([_run_dict(b) for b in bundles], indent=2, ensure_ascii=False)


def _run_dict(bundle: RunBundle) -> dict:
    run = bundle.run
    return {
        "id": run.id,
        "project": run.project,
        "agent": run.agent,
        "task": run.task,
        "task_type": run.task_type,
        "status": run.status.value,
        "started_at": iso(run.started_at),
        "completed_at": iso(run.completed_at),
        "duration_seconds": duration_seconds(run),
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "cost": cost_text(run.cost),
        "friction": run.friction,
        "eval_score_avg": eval_average(bundle.evaluations),
        "eval_count": len(bundle.evaluations),
        "evaluations": [_evaluation_dict(e) for e in bundle.evaluations],
        "notes": [_note_dict(n) for n in bundle.notes],
        "artifacts": [_artifact_dict(a) for a in bundle.artifacts],
    }


def _evaluation_dict(evaluation: Evaluation) -> dict:
    return {
        "id": evaluation.id,
        "evaluator": evaluation.evaluator,
        "criteria": evaluation.criteria,
        "score": evaluation.score,
        "notes": evaluation.notes,
        "created_at": iso(evaluation.created_at),
    }


def _note_dict(note: Note) -> dict:
    return {
        "id": note.id,
        "kind": note.kind.value,
        "text": note.text,
        "created_at": iso(note.created_at),
    }


def _artifact_dict(artifact: Artifact) -> dict:
    return {
        "id": artifact.id,
        "path": artifact.path,
        "created_at": iso(artifact.created_at),
    }
