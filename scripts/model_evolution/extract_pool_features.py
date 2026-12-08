"""从YOLO模型提取V1候选池特征和选样信号。"""

import argparse
import hashlib
import json
import math
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_pool(path, data_dir):
    data_dir = Path(data_dir).resolve()
    rows = []
    seen_ids = set()
    seen_paths = set()

    for number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue

        row = json.loads(line)

        if not isinstance(row, dict):
            raise ValueError(f"第{number}行不是对象")

        for field in ("sample_id", "group_id", "image_path"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"{field}不能为空")

        if row.get("split") != "pool":
            raise ValueError("只允许未标注pool样本")

        if any(k in row for k in (
            "gt_text", "ground_truth", "annotation", "label"
        )):
            raise ValueError("未标注候选池不能包含真值")

        sample_id = row["sample_id"]
        relative = Path(row["image_path"])

        if relative.is_absolute():
            raise ValueError("图片路径必须是相对路径")

        image = (data_dir / relative).resolve()

        if not image.is_relative_to(data_dir):
            raise ValueError("图片路径越界")

        if not image.is_file():
            raise FileNotFoundError(image)

        if sample_id in seen_ids or image in seen_paths:
            raise ValueError("候选池包含重复样本")

        seen_ids.add(sample_id)
        seen_paths.add(image)

        rows.append({
            "sample_id": sample_id,
            "group_id": row["group_id"],
            "image": image,
        })

    if not rows:
        raise ValueError("候选池为空")

    return sorted(rows, key=lambda r: r["sample_id"])


def read_feedback(path, eligible_ids, smoke):
    if path is None:
        if not smoke:
            raise ValueError("正式选样必须提供冻结反馈评分")
        return {sample_id: 0.0 for sample_id in eligible_ids}

    values = json.loads(Path(path).read_text(encoding="utf-8"))

    if not isinstance(values, dict):
        raise ValueError("反馈文件必须是sample_id到评分的映射")

    for sample_id in eligible_ids:
        if sample_id not in values:
            raise ValueError(f"缺少反馈评分: {sample_id}")

        score = values[sample_id]

        if (
            type(score) not in (int, float)
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise ValueError(f"非法反馈评分: {sample_id}")

    return values


def feedback_source_for_metadata(source, feedback_path, feedback):
    """Record offline provenance only when backed by a score file of all zeroes."""
    if source == "offline":
        if feedback_path is None:
            raise ValueError("offline反馈来源需要显式反馈分数文件")
        if any(score != 0.0 for score in feedback.values()):
            raise ValueError("offline候选不得包含非零反馈评分")
        return "offline"
    if source not in (None, "external"):
        raise ValueError("不支持的反馈来源")
    return "synthetic_zero" if feedback_path is None else "external"


def uncertainty_from_confidences(confidences):
    """最高检测框的置信度边界启发式；无框单独记录。"""
    if not confidences:
        return 0.0, None

    if any(not math.isfinite(v) or not 0 <= v <= 1 for v in confidences):
        raise ValueError("检测置信度无效")

    confidence = max(confidences)
    uncertainty = 1.0 - abs(2.0 * confidence - 1.0)

    return uncertainty, confidence


def extract_one(model, row, feedback_score, threshold):
    image = row["image"]

    embeddings = model.embed(
        source=str(image),
        imgsz=640,
        device=0,
        verbose=False,
    )

    if len(embeddings) != 1:
        raise RuntimeError("模型特征输出数量异常")

    feature = embeddings[0].detach().float().flatten().cpu().tolist()

    if not feature or any(not math.isfinite(v) for v in feature):
        raise RuntimeError("特征向量无效")

    if math.sqrt(sum(v * v for v in feature)) <= 1e-12:
        raise RuntimeError("特征向量为零")

    results = model.predict(
        source=str(image),
        imgsz=640,
        conf=threshold,
        device=0,
        verbose=False,
    )

    confidences = (
        results[0].boxes.conf.detach().float().cpu().tolist()
    )

    uncertainty, max_confidence = uncertainty_from_confidences(
        confidences
    )

    return {
        "sample_id": row["sample_id"],
        "group_id": row["group_id"],
        "split": "pool",
        "uncertainty": uncertainty,
        "feedback_score": float(feedback_score),
        "embedding": feature,
        "detection_count": len(confidences),
        "no_detection": len(confidences) == 0,
        "max_detection_confidence": max_confidence,
        "image_sha256": sha256_file(image),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pool", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--blocked-groups", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--feedback")
    parser.add_argument("--feedback-source", choices=("offline", "external"),
                        help="Explicitly mark verified offline zero scores; "
                             "unspecified file-backed sources remain external")
    parser.add_argument("--protocol")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--confidence-threshold", type=float, default=0.01)
    parser.add_argument("--candidates-out", required=True)
    parser.add_argument("--source-out", required=True)
    args = parser.parse_args()

    threshold = args.confidence_threshold

    if not 0 < threshold < 1:
        raise ValueError("confidence-threshold必须在0和1之间")

    if not args.smoke:
        if not args.protocol:
            raise ValueError("正式运行必须提供冻结实验协议")

        with Path(args.protocol).open(encoding="utf-8") as f:
            protocol = yaml.safe_load(f)

        if not isinstance(protocol, dict) or protocol.get("status") != "frozen":
            raise ValueError("实验协议尚未冻结")

    outputs = [
        Path(args.candidates_out).resolve(),
        Path(args.source_out).resolve(),
    ]

    if outputs[0] == outputs[1]:
        raise ValueError("两个输出路径不能相同")

    if any(path.exists() for path in outputs):
        raise FileExistsError("输出文件已存在，禁止覆盖")

    if __package__:
        from .select_v1 import load_blocked_groups
    else:
        from select_v1 import load_blocked_groups

    pool = read_pool(args.pool, args.data_dir)
    blocked = load_blocked_groups(args.blocked_groups)
    eligible = [r for r in pool if r["group_id"] not in blocked]

    if not eligible:
        raise ValueError("排除已有组后候选池为空")

    feedback = read_feedback(
        args.feedback,
        {r["sample_id"] for r in eligible},
        args.smoke,
    )

    source_label = feedback_source_for_metadata(
        args.feedback_source, args.feedback, feedback
    )

    from ultralytics import YOLO

    model_path = Path(args.model).resolve()
    manifest_path = Path(args.manifest).resolve()

    if not model_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("模型权重或Manifest不存在")

    model = YOLO(str(model_path))
    candidates = []

    for index, row in enumerate(eligible, 1):
        result = extract_one(
            model, row, feedback[row["sample_id"]], threshold
        )

        candidates.append(result)

        print(
            f"[{index}/{len(eligible)}] {row['sample_id']} "
            f"boxes={result['detection_count']} "
            f"uncertainty={result['uncertainty']:.4f}"
        )

    dims = {len(row["embedding"]) for row in candidates}

    if len(dims) != 1:
        raise RuntimeError("候选特征维度不一致")

    for path in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)

    with outputs[0].open("x", encoding="utf-8") as f:
        for row in candidates:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    metadata = {
        "schema_version": "0.1",
        "status": "smoke_completed" if args.smoke else "frozen",
        "round_id": "V1",
        "split": "pool",
        "smoke_only": args.smoke,
        "feedback_source": source_label,
        "feedback_source_explicit": args.feedback_source is not None,
        "feedback_score_origin": (
            "implicit_smoke_zero" if args.feedback is None else "supplied_score_file"
        ),
        "uncertainty_method": "top_box_confidence_margin",
        "zero_detection_policy": "score_zero_and_flag",
        "confidence_threshold": threshold,
        "feature_dimension": dims.pop(),
        "candidate_count": len(candidates),
        "no_detection_count": sum(x["no_detection"] for x in candidates),
        "candidates_sha256": sha256_file(outputs[0]),
        "dataset_manifest_sha256": sha256_file(manifest_path),
        "source_model_sha256": sha256_file(model_path),
        "pool_input_sha256": sha256_file(args.pool),
        "blocked_groups_sha256": sha256_file(args.blocked_groups),
        "feedback_sha256": (
            sha256_file(args.feedback) if args.feedback else None
        ),
        "protocol_sha256": (
            sha256_file(args.protocol) if args.protocol else None
        ),
    }

    with outputs[1].open("x", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("FEATURE DIMENSION:", metadata["feature_dimension"])
    print("ELIGIBLE SAMPLES:", len(candidates))
    print("NO DETECTION:", metadata["no_detection_count"])
    print("YOLO POOL FEATURE EXTRACTION: PASS")


if __name__ == "__main__":
    main()
