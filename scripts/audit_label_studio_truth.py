#!/usr/bin/env python3
"""Audit Label Studio task/completion provenance without changing the database."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path


def audit(database: Path) -> dict:
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        scalar = lambda query, args=(): connection.execute(query, args).fetchone()[0]
        project = {
            "tasks": scalar("select count(*) from task where project_id=1"),
            "predictions": scalar("select count(*) from prediction where project_id=1"),
            "completions": scalar("select count(*) from task_completion where project_id=1"),
            "labeled_tasks": scalar("select count(*) from task where project_id=1 and is_labeled=1"),
            "completions_with_prediction": scalar("select count(*) from task_completion where project_id=1 and prediction is not null"),
            "human_annotation_rows": scalar("select count(*) from task_completion where project_id=1 and prediction is null"),
            "prediction_model_versions": [row[0] for row in connection.execute("select distinct model_version from prediction where project_id=1 order by model_version")],
        }
        g2 = {
            str(project_id): {
                "tasks": scalar("select count(*) from task where project_id=?", (project_id,)),
                "predictions": scalar("select count(*) from prediction where project_id=?", (project_id,)),
                "completions": scalar("select count(*) from task_completion where project_id=?", (project_id,)),
            }
            for project_id in range(2, 7)
        }
    finally:
        connection.close()
    return {
        "schema_version": "label-studio-truth-audit.v1",
        "database": database.name,
        "source_predictions_are_not_human_truth": True,
        "project_1": project,
        "g2_projects": g2,
        "conclusion": "Project 1 has imported source-unreviewed predictions; rows without a prediction are the only database evidence this audit treats as human annotations.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/label_studio/runtime/label_studio.sqlite3"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit(args.database)
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
