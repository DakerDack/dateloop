#!/usr/bin/env python
"""One-command E2E smoke test for the DateLoop closed loop.

Flow: readiness -> predict -> correct feedback -> error feedback -> worker
conversion -> feedback stats -> admission policy -> draft switch rejection.

The script intentionally uses only the public HTTP API (plus the MinIO SDK for
one optional fixture object). It exits non-zero on the first failed assertion
and writes machine-readable plus human-readable evidence.

Examples:
    python scripts/e2e_smoke.py
    python scripts/e2e_smoke.py --api-url http://localhost:8080 --timeout 60
    python scripts/e2e_smoke.py --no-draft-check
"""

import argparse
import base64
import io
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = ROOT / "docs" / "evidence" / "IT-17"
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class SmokeFailure(Exception):
    pass


class HttpResult:
    def __init__(self, status, body, headers):
        self.status = status
        self.body = body
        self.headers = headers

    def json(self):
        if not self.body:
            return None
        return json.loads(self.body)


def load_dotenv(path):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


ENV = load_dotenv(ROOT / "deploy" / ".env")


def env_value(name, default=None):
    return os.environ.get(name) or ENV.get(name) or default


def request(method, url, token=None, json_body=None, multipart=None, headers=None):
    data = None
    final_headers = {"Accept": "application/json"}
    if headers:
        final_headers.update(headers)
    if token:
        final_headers["Authorization"] = "Bearer " + token
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        final_headers["Content-Type"] = "application/json"
    if multipart is not None:
        filename, content, content_type = multipart
        boundary = "----dateloop" + uuid.uuid4().hex
        chunks = [
            ("--" + boundary + "\r\n").encode(),
            (
                'Content-Disposition: form-data; name="file"; filename="%s"\r\n'
                % filename
            ).encode(),
            ("Content-Type: " + content_type + "\r\n\r\n").encode(),
            content,
            ("\r\n--" + boundary + "--\r\n").encode(),
        ]
        data = b"".join(chunks)
        final_headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
    req = Request(url, data=data, headers=final_headers, method=method)
    try:
        with urlopen(req, timeout=60) as response:
            return HttpResult(
                response.status, response.read().decode("utf-8"), dict(response.headers)
            )
    except HTTPError as exc:
        return HttpResult(exc.code, exc.read().decode("utf-8"), dict(exc.headers))


def make_image(seed):
    """Return a PNG unique to this run so feedback dedup never merges runs."""
    try:
        import random

        from PIL import Image

        rng = random.Random(seed)
        image = Image.new("RGB", (320, 160))
        image.putdata(
            [
                (rng.randrange(256), rng.randrange(256), rng.randrange(256))
                for _ in range(320 * 160)
            ]
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception:
        return TINY_PNG


class Smoke:
    def __init__(self, api_url, timeout, draft_check):
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.draft_check = draft_check
        self.internal = env_value("INTERNAL_API_TOKEN")
        self.admin = env_value("ADMIN_API_TOKEN")
        self.run_id = (
            "e2e-"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + "-"
            + uuid.uuid4().hex[:6]
        )
        self.steps = []
        self.started = datetime.now(timezone.utc)
        self.state = {}

    # -- evidence helpers -------------------------------------------------
    def record(self, name, status, detail=None, http=None):
        entry = {"step": name, "status": status}
        if http is not None:
            entry["http"] = http
        if detail:
            entry["detail"] = detail
        self.steps.append(entry)
        mark = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP", "info": "INFO"}[status]
        print("[%s] %s%s" % (mark, name, " :: " + str(detail) if detail else ""))

    def require(self, condition, message):
        if not condition:
            raise SmokeFailure(message)

    # -- HTTP helpers -----------------------------------------------------
    def get(self, path, token):
        return request("GET", self.api_url + path, token=token)

    def post_json(self, path, token, body, idempotency_key=None):
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return request(
            "POST",
            self.api_url + path,
            token=token,
            json_body=body,
            headers=headers,
        )

    def expect(self, result, expected, label):
        body = result.json()
        if result.status != expected:
            raise SmokeFailure(
                "%s: expected HTTP %s, got %s (%s)"
                % (label, expected, result.status, json.dumps(body, ensure_ascii=False)[:400])
            )
        return body

    # -- steps ------------------------------------------------------------
    def step_health(self):
        result = self.get("/health/ready", None)
        body = self.expect(result, 200, "readiness")
        self.require(body.get("status") == "ok", "readiness status is not ok")
        self.record(
            "health/ready",
            "pass",
            {"metadata_store": body["checks"].get("metadata_store"), "persistence": body["checks"].get("persistence")},
            result.status,
        )

    def step_stats_baseline(self):
        result = self.get("/api/v1/feedback/stats", self.internal)
        body = self.expect(result, 200, "feedback stats baseline")
        self.state["stats_before"] = body
        self.record("feedback/stats baseline", "info", body, result.status)

    def step_predict(self):
        result = request(
            "POST",
            self.api_url + "/api/v1/predict",
            token=self.internal,
            multipart=("smoke.png", make_image(self.run_id), "image/png"),
        )
        body = self.expect(result, 201, "predict")
        for key in ("snapshot_id", "model_id", "deployment_id", "image_sha256"):
            self.require(body.get(key), "predict response missing " + key)
        self.state["snapshot"] = body
        self.record(
            "predict",
            "pass",
            {
                "snapshot_id": body["snapshot_id"],
                "model_id": body["model_id"],
                "deployment_id": body["deployment_id"],
                "simulated": body.get("simulated"),
                "normalized_date": body["parsed_output"].get("normalized_date"),
            },
            result.status,
        )
        if body.get("simulated") is not True:
            self.record("predict simulated flag", "info", "simulated=%r" % body.get("simulated"))

    def step_snapshot_immutable(self):
        snapshot = self.state["snapshot"]
        result = self.get("/api/v1/predictions/" + snapshot["snapshot_id"], self.internal)
        body = self.expect(result, 200, "get prediction")
        self.require(
            body.get("image_sha256") == snapshot["image_sha256"],
            "snapshot image hash changed between reads",
        )
        self.require(
            body.get("parsed_output") == snapshot["parsed_output"],
            "snapshot parsed output changed between reads",
        )
        self.record("prediction snapshot read-back", "pass", {"snapshot_id": body["snapshot_id"]}, result.status)

    def step_correct_feedback(self):
        snapshot = self.state["snapshot"]
        payload = {
            "snapshot_id": snapshot["snapshot_id"],
            "is_correct": True,
            "error_types": [],
            "reporter_pseudo_id": "anon_e2e-smoke",
            "comment": "E2E: user confirms the prediction",
        }
        result = self.post_json(
            "/api/v1/feedback", self.internal, payload, self.run_id + "-correct"
        )
        receipt = self.expect(result, 201, "correct feedback")
        self.require(receipt.get("status") == "confirmed", "correct feedback is not confirmed")
        self.require(receipt.get("priority") == 0, "correct feedback priority must be 0")
        feedback_id = receipt["feedback_id"]

        fetched = self.expect(
            self.get("/api/v1/feedback/" + feedback_id, self.internal), 200, "get correct feedback"
        )
        self.require(fetched.get("status") == "confirmed", "persisted correct feedback is not confirmed")
        self.require(fetched.get("ls_task_id") is None, "correct feedback must not create an LS task")
        self.state["correct_feedback"] = fetched
        self.record(
            "feedback/correct",
            "pass",
            {
                "feedback_id": feedback_id,
                "status": fetched["status"],
                "priority": fetched["priority"],
                "ls_task_id": fetched["ls_task_id"],
            },
            result.status,
        )

    def step_error_feedback(self):
        snapshot = self.state["snapshot"]
        payload = {
            "snapshot_id": snapshot["snapshot_id"],
            "is_correct": False,
            "error_types": ["wrong_character"],
            "corrected_text": "2026-11-05",
            "reporter_pseudo_id": "anon_e2e-smoke",
            "comment": "E2E: wrong character in OCR output",
        }
        result = self.post_json(
            "/api/v1/feedback", self.internal, payload, self.run_id + "-error"
        )
        receipt = self.expect(result, 201, "error feedback")
        feedback_id = receipt["feedback_id"]
        self.state["error_feedback_id"] = feedback_id
        self.record(
            "feedback/error",
            "pass",
            {
                "feedback_id": feedback_id,
                "status": receipt["status"],
                "priority": receipt["priority"],
            },
            result.status,
        )

    def step_wait_converted(self):
        feedback_id = self.state["error_feedback_id"]
        deadline = time.time() + self.timeout
        last = None
        while time.time() < deadline:
            body = self.expect(
                self.get("/api/v1/feedback/" + feedback_id, self.internal),
                200,
                "poll feedback",
            )
            last = body
            if body.get("status") in ("converted", "failed", "rejected"):
                break
            time.sleep(2)
        status = (last or {}).get("status")
        self.require(status == "converted", "worker did not convert feedback (status=%r)" % status)
        self.require(bool(last.get("ls_task_id")), "converted feedback has no ls_task_id")
        self.state["converted_feedback"] = last
        self.record(
            "feedback/worker conversion",
            "pass",
            {"feedback_id": feedback_id, "status": status, "ls_task_id": last["ls_task_id"]},
            None,
        )

    def step_stats_after(self):
        result = self.get("/api/v1/feedback/stats", self.internal)
        after = self.expect(result, 200, "feedback stats")
        before = self.state["stats_before"]
        confirmed_delta = after.get("confirmed", 0) - before.get("confirmed", 0)
        converted_delta = after.get("converted", 0) - before.get("converted", 0)
        self.require(confirmed_delta >= 1, "stats confirmed did not increase")
        self.require(converted_delta >= 1, "stats converted did not increase")
        self.state["stats_after"] = after
        self.record(
            "feedback/stats",
            "pass",
            {
                "before": before,
                "after": after,
                "delta": {"confirmed": confirmed_delta, "converted": converted_delta},
            },
            result.status,
        )

    def step_policy(self):
        result = self.get("/api/v1/admission/policy", self.admin)
        body = self.expect(result, 200, "admission policy")
        self.state["policy"] = body
        self.record(
            "admission/policy",
            "pass",
            {
                "policy_version": body.get("policy_version"),
                "status": body.get("status"),
                "min_sample_count": body.get("min_sample_count"),
                "thresholds": body.get("thresholds"),
            },
            result.status,
        )

    def _upload_report(self, report_uri, model):
        try:
            from minio import Minio
        except Exception as exc:
            return False, "minio SDK unavailable: " + str(exc)
        endpoint = env_value("MINIO_ENDPOINT", "localhost:9000")
        if endpoint.startswith("http://"):
            endpoint = endpoint[len("http://"):]
            secure = False
        elif endpoint.startswith("https://"):
            endpoint = endpoint[len("https://"):]
            secure = True
        else:
            secure = env_value("MINIO_SECURE", "false").lower() in ("1", "true", "yes")
        access = env_value("MINIO_ROOT_USER") or env_value("MINIO_ACCESS_KEY")
        secret = env_value("MINIO_ROOT_PASSWORD") or env_value("MINIO_SECRET_KEY")
        if not access or not secret:
            return False, "MINIO credentials not configured"
        if not report_uri.startswith("s3://"):
            return False, "report URI is not s3://"
        bucket, _, key = report_uri[len("s3://"):].partition("/")
        if not bucket or not key:
            return False, "report URI missing bucket/key"
        report = {
            "policy_version": self.state["policy"]["policy_version"],
            "report_uri": report_uri,
            "decision": "passed",
            "evaluated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "model_id": model["model_id"],
            "dataset_id": model.get("dataset_id") or "ds_" + "0" * 26,
            "component_weights": [
                {
                    "artifact_id": component["artifact_id"],
                    "weights_sha256": component["weights_sha256"],
                }
                for component in model.get("components", [])
            ],
            "metrics": {
                "eval_dataset_id": model.get("dataset_id") or "ds_" + "0" * 26,
                "eval_split": "val",
                "sample_count": 1,
                "detection": {"mAP50": 0.0, "mAP50_95": 0.0},
                "ocr": {"exact_match": 0.0, "cer": 1.0},
                "e2e": {"accuracy": 0.0, "definition_version": "e2e-v1"},
            },
            "checks": {"val_metrics_present": False},
        }
        try:
            client = Minio(endpoint, access_key=access, secret_key=secret, secure=secure)
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket)
            raw = json.dumps(report, ensure_ascii=False).encode("utf-8")
            client.put_object(
                bucket, key, io.BytesIO(raw), len(raw), content_type="application/json"
            )
            return True, "uploaded"
        except Exception as exc:
            return False, "upload failed: " + str(exc)[:200]

    def step_draft_rejection(self):
        policy = self.state["policy"]
        if not self.draft_check:
            self.record("deployments/switch draft rejection", "skip", "--no-draft-check")
            return
        if policy.get("status") != "draft":
            self.record(
                "deployments/switch draft rejection",
                "skip",
                "policy status is %r, not draft" % policy.get("status"),
            )
            return

        model = self.expect(
            self.get("/api/v1/models/" + self.state["snapshot"]["model_id"], self.internal),
            200,
            "get model",
        )
        report_uri = "s3://%s/e2e/%s/admission_report.json" % (
            env_value("MINIO_BUCKET", "dateloop"),
            self.run_id,
        )
        uploaded, message = self._upload_report(report_uri, model)
        if not uploaded:
            self.record("deployments/switch draft rejection", "skip", message)
            return

        body = {
            "model_id": model["model_id"],
            "admission_report_uri": report_uri,
            "admission_policy_version": policy["policy_version"],
            "operator": "e2e-smoke",
            "reason": "E2E: draft policy must be rejected",
        }
        result = self.post_json("/api/v1/deployments/switch", self.admin, body)
        response = self.expect(result, 409, "draft switch")
        self.require(
            response.get("code") == "ADMISSION_POLICY_UNCONFIGURED",
            "unexpected rejection code: %r" % response.get("code"),
        )
        self.record(
            "deployments/switch draft rejection",
            "pass",
            {"http": 409, "code": response["code"], "report_uri": report_uri},
            result.status,
        )

    # -- runner -----------------------------------------------------------
    def run(self):
        try:
            self.step_health()
            self.step_stats_baseline()
            self.step_predict()
            self.step_snapshot_immutable()
            self.step_correct_feedback()
            self.step_error_feedback()
            self.step_wait_converted()
            self.step_stats_after()
            self.step_policy()
            self.step_draft_rejection()
        except SmokeFailure as exc:
            self.record("run", "fail", str(exc))
            return False
        except (URLError, OSError) as exc:
            self.record("run", "fail", "transport error: " + str(exc))
            return False
        self.record("run", "pass", "all steps passed")
        return True

    def evidence(self, passed):
        finished = datetime.now(timezone.utc)
        return {
            "run_id": self.run_id,
            "started_at": self.started.isoformat(),
            "finished_at": finished.isoformat(),
            "api_url": self.api_url,
            "passed": passed,
            "steps": self.steps,
            "ids": {
                "snapshot_id": self.state.get("snapshot", {}).get("snapshot_id"),
                "correct_feedback_id": self.state.get("correct_feedback", {}).get("feedback_id"),
                "error_feedback_id": self.state.get("error_feedback_id"),
                "ls_task_id": self.state.get("converted_feedback", {}).get("ls_task_id"),
                "model_id": self.state.get("snapshot", {}).get("model_id"),
            },
        }


def write_evidence(out_dir, report):
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "e2e_smoke.json"
    txt_path = out_dir / "e2e_smoke.txt"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# DateLoop E2E smoke",
        "",
        "- run_id: " + report["run_id"],
        "- api_url: " + report["api_url"],
        "- started_at: " + report["started_at"],
        "- finished_at: " + report["finished_at"],
        "- result: " + ("PASS" if report["passed"] else "FAIL"),
        "",
        "| step | status | http | detail |",
        "| --- | --- | --- | --- |",
    ]
    for step in report["steps"]:
        detail = step.get("detail")
        if isinstance(detail, (dict, list)):
            detail = json.dumps(detail, ensure_ascii=False)
        detail = (str(detail) if detail is not None else "").replace("|", "\\|")
        if len(detail) > 300:
            detail = detail[:297] + "..."
        lines.append(
            "| %s | %s | %s | %s |"
            % (step["step"], step["status"], step.get("http", ""), detail)
        )
    ids = report.get("ids") or {}
    lines += [
        "",
        "## IDs",
        "",
    ]
    for key, value in ids.items():
        lines.append("- %s: %s" % (key, value))
    lines.append("")
    txt_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, txt_path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url",
        default=env_value("DATELOOP_API_URL", "http://localhost:8080"),
        help="API base URL (default: http://localhost:8080)",
    )
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help="evidence directory (default: docs/evidence/IT-17)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="seconds to wait for the feedback worker (default: 30)",
    )
    parser.add_argument(
        "--no-draft-check",
        action="store_true",
        help="skip the draft-policy switch rejection step",
    )
    args = parser.parse_args(argv)

    smoke = Smoke(args.api_url, args.timeout, not args.no_draft_check)
    if not smoke.internal or not smoke.admin:
        print(
            "INTERNAL_API_TOKEN and ADMIN_API_TOKEN are required "
            "(environment or deploy/.env)"
        )
        return 2

    passed = smoke.run()
    json_path, txt_path = write_evidence(Path(args.out_dir), smoke.evidence(passed))
    print("\nEvidence: %s\n          %s" % (json_path, txt_path))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
