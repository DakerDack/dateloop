#!/usr/bin/env python3
"""C-03 smoke: authenticate to Label Studio, create a project/task, read it back.

Reads LABEL_STUDIO_URL / LABEL_STUDIO_API_TOKEN from deploy/.env or environment.
Never prints the token or writes it into evidence.
"""

import base64
import io
import json
import os
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.ids import new_id  # noqa: E402
from app.labelstudio import LabelStudioClient, LabelStudioError  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence" / "IT-05"
PROJECT_TITLE = "DateLoop C-03 Smoke"
LABEL_CONFIG = """<View>
  <Image name="image" value="$image" zoom="true"/>
  <RectangleLabels name="date_region" toName="image">
    <Label value="date_region" background="#FFA39E"/>
  </RectangleLabels>
  <TextArea name="transcription" toName="date_region" perRegion="true" editable="true"/>
</View>"""


def load_env(path):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def png_data_uri():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 32), (255, 255, 255)).save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/png;base64," + encoded


def main():
    env = load_env(ROOT / "deploy" / ".env")
    base_url = os.environ.get("LABEL_STUDIO_URL") or env.get(
        "LABEL_STUDIO_URL", "http://localhost:8081"
    )
    token = os.environ.get("LABEL_STUDIO_API_TOKEN") or env.get(
        "LABEL_STUDIO_API_TOKEN", ""
    )
    if not token:
        raise SystemExit("LABEL_STUDIO_API_TOKEN is missing")

    client = LabelStudioClient(base_url, token)
    evidence = {"base_url": base_url, "auth_scheme": "Token"}
    try:
        status, health = client.health()
        evidence["health_status"] = status

        projects = client.list_projects()
        project = next((p for p in projects if p.get("title") == PROJECT_TITLE), None)
        if project is None:
            project = client.create_project(PROJECT_TITLE, LABEL_CONFIG)
            evidence["project_created"] = True
        else:
            evidence["project_created"] = False
        project_id = project["id"]
        evidence["project_id"] = project_id
        evidence["project_title"] = project.get("title")

        feedback_id = new_id("fb_")
        snapshot_id = new_id("snap_")
        task_data = {
            "image": png_data_uri(),
            "feedback_id": feedback_id,
            "snapshot_id": snapshot_id,
            "external_id": feedback_id,
        }
        task = client.create_task(project_id, task_data)
        task_id = task["id"]
        evidence["task_id"] = task_id
        evidence["feedback_id"] = feedback_id
        evidence["snapshot_id"] = snapshot_id

        fetched = client.get_task(task_id)
        evidence["task_read_status"] = 200
        evidence["external_id_in_task"] = (
            fetched.get("data", {}).get("external_id") == feedback_id
        )

        try:
            prediction = client.create_prediction(
                task_id,
                [
                    {
                        "from_name": "date_region",
                        "to_name": "image",
                        "type": "rectanglelabels",
                        "value": {
                            "x": 10,
                            "y": 10,
                            "width": 20,
                            "height": 10,
                            "rotation": 0,
                            "rectanglelabels": ["date_region"],
                        },
                    }
                ],
            )
            evidence["prediction_created"] = True
            evidence["prediction_id"] = prediction.get("id")
        except LabelStudioError as exc:
            evidence["prediction_created"] = False
            evidence["prediction_error"] = {
                "status": exc.status_code,
                "body": exc.body,
            }

        if not evidence.get("external_id_in_task"):
            raise SystemExit("task was created but external_id was not stored")
    finally:
        client.close()

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "labelstudio-smoke.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
