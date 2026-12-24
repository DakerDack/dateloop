import io
import json
import os
import uuid

import gradio as gr
import httpx
from PIL import Image, ImageDraw, ImageFont

API_BASE = os.environ.get("API_BASE_URL", "http://localhost:8080").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "")
ADMIN_TOKEN = os.environ.get("ADMIN_API_TOKEN", "")
LABEL_STUDIO_URL = os.environ.get("LABEL_STUDIO_URL", "http://localhost:8081")

ERROR_TYPES = [
    ("漏检日期区域", "missed_date_region"),
    ("误检区域", "false_positive_region"),
    ("框偏移", "box_offset"),
    ("错字", "wrong_character"),
    ("漏字", "missing_character"),
    ("多字", "extra_character"),
    ("格式解析错误", "format_parse_error"),
    ("模糊", "blur"),
    ("反光", "glare"),
    ("倾斜", "tilt"),
    ("遮挡", "occlusion"),
    ("低分辨率", "low_resolution"),
    ("其他", "other"),
]
LABEL_TO_VALUE = dict(ERROR_TYPES)
ERROR_LABELS = [label for label, _ in ERROR_TYPES]


def _headers(admin=False):
    token = ADMIN_TOKEN if admin else INTERNAL_TOKEN
    return {"Authorization": "Bearer " + token}


def _error_text(response):
    try:
        data = response.json()
        return json.dumps(data, ensure_ascii=False)[:800]
    except Exception:
        return response.text[:800]


def annotate(image, detections):
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None
    for item in detections or []:
        box = item.get("box") or {}
        x1, y1, x2, y2 = box.get("x1"), box.get("y1"), box.get("x2"), box.get("y2")
        if None in (x1, y1, x2, y2):
            continue
        draw.rectangle([x1, y1, x2, y2], outline=(255, 0, 0), width=3)
        text = "{} {:.2f}".format(item.get("label", "date_region"), float(item.get("score", 0)))
        draw.text((x1 + 4, max(0, y1 - 14)), text, fill=(255, 0, 0), font=font)
    return canvas


def predict(image):
    if image is None:
        return None, "请先上传图片。", None
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.post(
                API_BASE + "/api/v1/predict",
                headers=_headers(),
                files={"file": ("upload.png", buffer.getvalue(), "image/png")},
                data={"request_id": "ui-" + uuid.uuid4().hex[:16]},
            )
        if response.status_code != 201:
            return None, "识别失败：`{}` {}".format(response.status_code, _error_text(response)), None
        data = response.json()
        parsed = data.get("parsed_output") or {}
        annotated = annotate(image, parsed.get("detections"))
        ocr_lines = [
            "- `{}` (score={})".format(
                item.get("text", ""),
                item.get("score"),
            )
            for item in parsed.get("ocr", [])
        ]
        simulated = data.get("simulated")
        simulated_note = (
            "当前为 Mock 推理，结果不代表模型性能。"
            if simulated
            else "当前为真实 native 模型结果。"
        )
        info = "\n".join(
            [
                "### 识别结果",
                "- **snapshot_id**：`{}`".format(data.get("snapshot_id")),
                "- **model / deployment**：`{}` / `{}`".format(
                    data.get("model_id"), data.get("deployment_id")
                ),
                "- **归一化日期**：`{}`".format(parsed.get("normalized_date")),
                "- **解析状态**：`{}`".format(parsed.get("parse_status")),
                "- **OCR**：",
                *(ocr_lines or ["- （无）"]),
                "",
                "> **simulated={}**：{}".format(simulated, simulated_note),
            ]
        )
        return annotated, info, data.get("snapshot_id")
    except Exception as exc:
        return None, "识别异常：`{}`".format(str(exc)[:500]), None


def submit_feedback(snapshot_id, verdict, error_labels, corrected_text, comment):
    if not snapshot_id:
        return "请先完成一次识别。", refresh_stats()
    is_correct = verdict == "正确"
    if not is_correct and not error_labels:
        return "有误反馈至少选择一个错误类型。", refresh_stats()
    error_types = [
        LABEL_TO_VALUE[label] for label in (error_labels or []) if label in LABEL_TO_VALUE
    ]
    payload = {
        "snapshot_id": snapshot_id,
        "is_correct": is_correct,
        "error_types": error_types,
        "corrected_text": None if is_correct else (corrected_text or None),
        "comment": comment or None,
        "reporter_pseudo_id": "anon_webui",
    }
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                API_BASE + "/api/v1/feedback",
                headers={**_headers(), "Idempotency-Key": "ui-" + uuid.uuid4().hex},
                json=payload,
            )
        if response.status_code != 201:
            return "反馈提交失败：`{}` {}".format(response.status_code, _error_text(response)), refresh_stats()
        data = response.json()
        if is_correct:
            message = (
                "已确认 **正确**：feedback_id=`{}`，status=`{}`。\n\n"
                "正确样本会作为负反馈证据留存在快照/反馈表中，"
                "**不会**创建 Label Studio 重标注任务。"
            ).format(data.get("feedback_id"), data.get("status"))
        else:
            message = (
                "反馈已提交：`{}`，status=`{}`，report_count={}，priority={:.2f}。\n\n"
                "worker 会在数秒内同步到 Label Studio；可在 `{}` 查看任务。"
            ).format(
                data.get("feedback_id"),
                data.get("status"),
                data.get("report_count"),
                float(data.get("priority", 0)),
                LABEL_STUDIO_URL,
            )
        return message, refresh_stats()
    except Exception as exc:
        return "反馈异常：`{}`".format(str(exc)[:500]), refresh_stats()


def reset_prediction(image):
    """Clear stale snapshot/result when the uploaded image changes or is removed."""
    if image is None:
        return None, "图片已清空，请上传图片后重新识别。", None, ""
    return None, "图片已更换，旧结果与旧快照已清除；请重新点击“识别”。", None, ""


def refresh_stats():
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.get(API_BASE + "/api/v1/feedback/stats", headers=_headers())
        if response.status_code != 200:
            return "统计不可用：{}".format(_error_text(response))
        data = response.json()
        by_error = data.get("by_error_type") or {}
        error_rows = "\n".join("| `{}` | {} |".format(k, v) for k, v in sorted(by_error.items())) or "| - | 0 |"
        return (
            "### 反馈统计\n\n"
            "| 状态 | 数量 |\n| --- | --- |\n"
            "| pending | {} |\n| syncing | {} |\n| converted | {} |\n"
            "| confirmed（正确） | {} |\n| failed | {} |\n| rejected | {} |\n\n"
            "**平均优先级**：{:.2f}\n\n"
            "| 错误类型 | 次数 |\n| --- | --- |\n{}"
        ).format(
            data.get("pending", 0),
            data.get("syncing", 0),
            data.get("converted", 0),
            data.get("confirmed", 0),
            data.get("failed", 0),
            data.get("rejected", 0),
            float(data.get("avg_priority", 0)),
            error_rows,
        )
    except Exception as exc:
        return "统计异常：`{}`".format(str(exc)[:500])


def load_admission_policy():
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.get(
                API_BASE + "/api/v1/admission/policy", headers=_headers(admin=True)
            )
        if response.status_code != 200:
            return "准入策略不可用：`{}` {}".format(
                response.status_code, _error_text(response)
            )
        data = response.json()
        thresholds = data.get("thresholds") or {}
        return (
            "### 准入策略\n"
            "- **policy_version**：`{}`\n"
            "- **status**：`{}`\n"
            "- **min_sample_count**：`{}`\n"
            "- **min_detection_map50**：`{}`\n"
            "- **min_ocr_exact_match**：`{}`\n"
            "- **max_ocr_cer**：`{}`\n"
            "- **max_p95_latency_ms**：`{}`\n"
            "- **max_size_bytes**：`{}`\n\n"
            "> status 不是 `active` 时，后端会拒绝一切模型切换。"
        ).format(
            data.get("policy_version"),
            data.get("status"),
            data.get("min_sample_count"),
            thresholds.get("min_detection_map50"),
            thresholds.get("min_ocr_exact_match"),
            thresholds.get("max_ocr_cer"),
            thresholds.get("max_p95_latency_ms"),
            thresholds.get("max_size_bytes"),
        )
    except Exception as exc:
        return "读取准入策略异常：`{}`".format(str(exc)[:500])


def load_models_deployments():
    try:
        with httpx.Client(timeout=15.0) as client:
            models_resp = client.get(API_BASE + "/api/v1/models", headers=_headers())
            deployments_resp = client.get(
                API_BASE + "/api/v1/deployments", headers=_headers(admin=True)
            )
        if models_resp.status_code != 200 or deployments_resp.status_code != 200:
            return "无法读取模型/部署：models={} deployments={}".format(
                models_resp.status_code, deployments_resp.status_code
            )
        models = models_resp.json()
        deployments = deployments_resp.json()
        model_lines = [
            "- `{}` status=`{}` dataset=`{}`".format(
                m.get("model_id"), m.get("status"), m.get("dataset_id")
            )
            for m in models
        ]
        deployment_lines = [
            "- `{}` model=`{}` status=`{}` previous=`{}`".format(
                d.get("deployment_id"),
                d.get("model_id"),
                d.get("status"),
                d.get("previous_deployment_id"),
            )
            for d in deployments
        ]
        return "### 模型版本\n{}\n\n### 部署记录\n{}".format(
            "\n".join(model_lines) or "- （空）",
            "\n".join(deployment_lines) or "- （空）",
        )
    except Exception as exc:
        return "读取异常：`{}`".format(str(exc)[:500])


def switch_model(model_id, admission_uri, policy_version):
    if not model_id or not admission_uri or not policy_version:
        return "model_id、admission_report_uri、admission_policy_version 都必填。"
    try:
        with httpx.Client(timeout=15.0) as client:
            policy_resp = client.get(
                API_BASE + "/api/v1/admission/policy", headers=_headers(admin=True)
            )
        if policy_resp.status_code == 200:
            policy = policy_resp.json()
            if policy.get("status") != "active":
                return (
                    "切换被阻止：当前准入策略 `{}` 的 status 是 `{}`，"
                    "必须由 B 提供真实 val 阈值并改为 `active` 后才能切换。"
                ).format(policy.get("policy_version"), policy.get("status"))
            if policy.get("policy_version") != policy_version:
                return "切换被阻止：请求的 policy_version=`{}` 与当前策略 `{}` 不一致。".format(
                    policy_version, policy.get("policy_version")
                )
    except Exception as exc:
        return "切换异常：无法读取准入策略 `{}`".format(str(exc)[:500])
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                API_BASE + "/api/v1/deployments/switch",
                headers=_headers(admin=True),
                json={
                    "model_id": model_id,
                    "admission_report_uri": admission_uri,
                    "admission_policy_version": policy_version,
                    "operator": "webui",
                    "reason": "UI switch",
                },
            )
        if response.status_code != 200:
            return "切换失败：`{}` {}".format(response.status_code, _error_text(response))
        data = response.json()
        return "切换成功：deployment=`{}` model=`{}` status=`{}`".format(
            data.get("deployment_id"), data.get("model_id"), data.get("status")
        )
    except Exception as exc:
        return "切换异常：`{}`".format(str(exc)[:500])


def rollback_deployment():
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                API_BASE + "/api/v1/deployments/rollback",
                headers=_headers(admin=True),
                json={"operator": "webui", "reason": "UI rollback"},
            )
        if response.status_code != 200:
            return "回滚失败：`{}` {}".format(response.status_code, _error_text(response))
        data = response.json()
        return "回滚成功：deployment=`{}` model=`{}` status=`{}`".format(
            data.get("deployment_id"), data.get("model_id"), data.get("status")
        )
    except Exception as exc:
        return "回滚异常：`{}`".format(str(exc)[:500])


with gr.Blocks(title="DateLoop") as demo:
    gr.Markdown(
        "# DateLoop · 日期喷码识别与反馈闭环\n"
        "上传图片 → 检测/OCR → 人工反馈 → Label Studio 回流；推理后端由 API 配置决定，"
        "`simulated=true` 表示 Mock，`simulated=false` 表示真实 native 模型。"
    )
    with gr.Tab("识别与反馈"):
        with gr.Row():
            with gr.Column():
                image_in = gr.Image(type="pil", label="上传图片")
                predict_btn = gr.Button("识别", variant="primary")
                verdict = gr.Radio(["有误", "正确"], value="有误", label="识别是否正确")
                error_types = gr.CheckboxGroup(
                    choices=ERROR_LABELS, label="错误类型（有误时至少选一个）"
                )
                corrected_text = gr.Textbox(
                    label="改正文本（可选）", placeholder="例如 2026-11-04"
                )
                comment = gr.Textbox(label="备注（可选）", lines=2)
                feedback_btn = gr.Button("提交反馈")
                snapshot_state = gr.State(None)
            with gr.Column():
                image_out = gr.Image(label="检测结果")
                info = gr.Markdown("等待识别…")
                feedback_status = gr.Markdown()
                stats = gr.Markdown("等待统计…")
                refresh_btn = gr.Button("刷新统计")
        predict_btn.click(
            predict, inputs=[image_in], outputs=[image_out, info, snapshot_state]
        )
        image_in.change(
            reset_prediction,
            inputs=[image_in],
            outputs=[image_out, info, snapshot_state, feedback_status],
        )
        feedback_btn.click(
            submit_feedback,
            inputs=[snapshot_state, verdict, error_types, corrected_text, comment],
            outputs=[feedback_status, stats],
        )
        refresh_btn.click(refresh_stats, outputs=[stats])
        demo.load(refresh_stats, outputs=[stats])

    with gr.Tab("部署管理"):
        gr.Markdown(
            "用于本机课程演示的模型版本切换/回滚。**切换需要真实 admission report + policy**；"
            "本机 native 演示使用 `configs/admission_policy.v1-demo-active.json`，仓库默认策略仍为 `draft`。"
            "Docker API 默认仍为 Mock；请勿把 Mock 结果当作真实模型性能。"
        )
        policy_info = gr.Markdown("等待加载…")
        deploy_info = gr.Markdown("等待加载…")
        refresh_deploy_btn = gr.Button("刷新模型/部署")
        with gr.Row():
            model_id = gr.Textbox(label="model_id")
            admission_uri = gr.Textbox(label="admission_report_uri (s3://...)")
            policy_version = gr.Textbox(label="admission_policy_version", value="admission-v1")
        with gr.Row():
            switch_btn = gr.Button("切换模型")
            rollback_btn = gr.Button("回滚")
        deploy_result = gr.Markdown()
        refresh_deploy_btn.click(
            load_models_deployments, outputs=[deploy_info]
        ).then(load_admission_policy, outputs=[policy_info])
        switch_btn.click(
            switch_model,
            inputs=[model_id, admission_uri, policy_version],
            outputs=[deploy_result],
        )
        rollback_btn.click(rollback_deployment, outputs=[deploy_result])
        demo.load(load_models_deployments, outputs=[deploy_info])
        demo.load(load_admission_policy, outputs=[policy_info])

    with gr.Tab("说明"):
        gr.Markdown(
            "- API 文档：`/docs`（API 容器 8080）\n"
            "- Label Studio：`{}`\n"
            "- 当前状态：Docker API 默认 Mock；native API（8090）提供真实 V0/V1，当前 active 为 V0；"
            "V1 已注册但 deployment 为 rolled_back；默认 admission policy 仍 `draft`；\n"
            "- ONNX detector 轻量化对比无压缩/精度收益（mAP/E2E 略降、体积更大、全链路未更快），详见 `docs/evidence/IT-64/`；\n"
            "- 正确反馈以 `is_correct=true` 持久化为 `confirmed`，不创建 Label Studio 任务；"
            "有误反馈会创建 Label Studio 任务。\n"
            "- 准入策略默认 `draft`，默认配置下切换会被拒绝；本机课程演示使用独立 demo-active 副本。\n"
            "- 签名媒体 URL TTL 1h；过期后需重新创建任务。".format(LABEL_STUDIO_URL)
        )


if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860, show_error=True)
