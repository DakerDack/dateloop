"""DateLoop PaddleOCR检查点推理与逐样本记录。"""

import argparse
import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "third_party/PaddleOCR"
PINNED_COMMIT = "b03f46425e8ff4442b268ce449e3eef758146cd4"

sys.path.insert(0, str(SOURCE))


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path, expected, role):
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    if not isinstance(expected, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", expected
    ):
        raise ValueError(f"{role}哈希格式不正确")

    actual = sha256_file(path)
    if actual.lower() != expected.lower():
        raise ValueError(f"{role}哈希不匹配")

    return actual


def read_eval_list(label_file, data_dir):
    """检查验证集路径、样本唯一性和真值完整性。"""
    data_dir = Path(data_dir).resolve()
    samples = []
    seen = set()

    for number, line in enumerate(
        Path(label_file).read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue

        parts = line.split("\t")
        if len(parts) != 2:
            raise ValueError(f"标注文件第{number}行格式错误")

        sample_id, gt_text = parts

        if not sample_id or not gt_text:
            raise ValueError(f"第{number}行缺少路径或真值")

        relative = Path(sample_id)
        if relative.is_absolute():
            raise ValueError("样本路径必须相对于数据目录")

        image_path = (data_dir / relative).resolve()
        if not image_path.is_relative_to(data_dir):
            raise ValueError("样本路径越过数据目录")

        if sample_id in seen:
            raise ValueError(f"重复样本ID: {sample_id}")

        if not image_path.is_file():
            raise FileNotFoundError(image_path)

        seen.add(sample_id)
        samples.append((sample_id, gt_text, image_path))

    if not samples:
        raise ValueError("验证集为空")

    return samples


def verify_training_metadata(path, model_hash, config_hash, list_hash):
    record = json.loads(Path(path).read_text(encoding="utf-8"))

    if record.get("status") != "completed":
        raise ValueError("训练记录尚未完成")

    expected = {
        "best_weights_sha256": model_hash,
        "resolved_config_sha256": config_hash,
        "val_list_sha256": list_hash,
        "paddleocr_source_commit": PINNED_COMMIT,
    }

    for field, actual in expected.items():
        value = record.get(field)
        if not isinstance(value, str) or value.lower() != actual.lower():
            raise ValueError(f"训练来源不一致: {field}")

    return record


def run_inference(config_path, weights, samples):
    import numpy as np
    import paddle
    import yaml

    from ppocr.data import create_operators, transform
    from ppocr.modeling.architectures import build_model
    from ppocr.postprocess import build_post_process
    from ppocr.utils.save_load import load_model

    paddle.set_device("gpu:0")

    with Path(config_path).open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    cfg["Global"]["checkpoints"] = str(Path(weights).resolve())
    cfg["Global"]["pretrained_model"] = None
    cfg["Global"]["infer_mode"] = True

    post = build_post_process(cfg["PostProcess"], cfg["Global"])
    char_num = len(post.character)

    cfg["Architecture"]["Head"]["out_channels_list"] = {
        "CTCLabelDecode": char_num,
        "NRTRLabelDecode": char_num + 3,
    }

    model = build_model(cfg["Architecture"])
    load_model(cfg, model)
    model.eval()

    transforms = []
    for item in cfg["Eval"]["dataset"]["transforms"]:
        op = copy.deepcopy(item)
        name = next(iter(op))

        if "Label" in name:
            continue

        if name == "RecResizeImg":
            op[name]["infer_mode"] = True

        if name == "KeepKeys":
            op[name]["keep_keys"] = ["image"]

        transforms.append(op)

    ops = create_operators(transforms, cfg["Global"])
    rows = []

    with paddle.no_grad():
        for sample_id, gt_text, image_path in samples:
            processed = transform(
                {"image": image_path.read_bytes()}, ops
            )
            if processed is None:
                raise RuntimeError(
                    f"图像预处理失败: {sample_id}"
                )

            tensor = paddle.to_tensor(
                np.expand_dims(processed[0], axis=0)
            )
            result = post(model(tensor))

            rows.append({
                "sample_id": sample_id,
                "gt_text": gt_text,
                "pred_text": result[0][0],
                "confidence": float(result[0][1]),
            })

    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--eval-list", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--expected-model-sha256", required=True)
    parser.add_argument("--expected-list-sha256", required=True)
    parser.add_argument("--train-metadata")
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--metadata-out", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    config_path = Path(args.config).resolve()
    model_path = Path(args.model).resolve()
    list_path = Path(args.eval_list).resolve()
    predictions = Path(args.predictions).resolve()
    metadata_out = Path(args.metadata_out).resolve()

    if predictions == metadata_out:
        raise ValueError("预测文件和元数据文件不能相同")

    for output in (predictions, metadata_out):
        if output.exists():
            raise FileExistsError(
                f"拒绝覆盖已有输出: {output}"
            )

    source_commit = subprocess.check_output(
        ["git", "-C", str(SOURCE), "rev-parse", "HEAD"],
        text=True,
    ).strip()

    if source_commit != PINNED_COMMIT:
        raise ValueError("PaddleOCR源码版本不匹配")

    model_hash = verify_file(
        model_path, args.expected_model_sha256, "模型"
    )
    list_hash = verify_file(
        list_path, args.expected_list_sha256, "评价清单"
    )

    if not config_path.is_file():
        raise FileNotFoundError(config_path)

    config_hash = sha256_file(config_path)
    samples = read_eval_list(list_path, args.data_dir)

    training_record = None
    if args.train_metadata:
        training_record = verify_training_metadata(
            args.train_metadata, model_hash, config_hash, list_hash
        )

    print("PREFLIGHT: PASS")
    print("Samples:", len(samples))
    print("Training metadata verified:", training_record is not None)

    if args.check:
        return

    rows = run_inference(config_path, model_path, samples)

    predictions.parent.mkdir(parents=True, exist_ok=True)
    metadata_out.parent.mkdir(parents=True, exist_ok=True)

    with predictions.open("x", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    metadata = {
        "schema_version": "0.1",
        "status": "completed",
        "evaluation_type": "model_inference",
        "eval_split": "val",
        "evaluated_samples": len(rows),
        "model_sha256": model_hash,
        "config_sha256": config_hash,
        "eval_list_sha256": list_hash,
        "predictions_sha256": sha256_file(predictions),
        "paddleocr_source_commit": source_commit,
        "training_metadata_verified": training_record is not None,
        "training_metadata_sha256": (
            sha256_file(args.train_metadata)
            if args.train_metadata else None
        ),
        "dataset_version": (
            training_record.get("dataset_version")
            if training_record else None
        ),
    }

    with metadata_out.open("x", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("Predictions:", predictions)
    print("Metadata:", metadata_out)
    print("OCR MODEL INFERENCE: PASS")


if __name__ == "__main__":
    main()
