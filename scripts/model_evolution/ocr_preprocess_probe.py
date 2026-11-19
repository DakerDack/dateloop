"""Compare deterministic OCR input variants on A's *provisional* smoke crops.
No training, no locked_test, no modification of source labels or models.
This is a diagnostic probe, NOT a formal V0 measurement.
"""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageOps

VARIANTS = ("original", "gray_autocontrast", "nearest_2x")


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def private_path(root, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError("missing image path")
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("unsafe image path")
    p = (root / rel).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():
        raise ValueError("image missing or outside package")
    return p


def load_samples(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    rows = manifest.get("samples")
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty or invalid manifest")
    result, seen = [], set()
    for row in rows:
        split, review_id = row.get("split"), row.get("review_id")
        if split not in ("train", "val"):
            raise ValueError("only provisional train/val allowed; locked_test prohibited")
        for crop in row.get("crops", []):
            crop_id = crop.get("crop_id")
            key = (review_id, crop_id)
            if key in seen or not isinstance(crop_id, str) or not crop_id:
                raise ValueError("invalid or duplicate crop ID")
            seen.add(key)
            image_path = private_path(root, crop.get("image_path"))
            actual = file_hash(image_path)
            if actual != crop.get("sha256"):
                raise ValueError("A crop SHA-256 mismatch")
            reference = crop.get("text")
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError("missing raw transcription")
            result.append({"review_id": review_id, "crop_id": crop_id, "split": split,
                           "image_path": image_path, "reference": reference,
                           "source_sha256": actual})
    if not result:
        raise ValueError("manifest has no crops")
    return result


def preprocess(image, variant):
    rgb = image.convert("RGB")
    if variant == "original":
        return rgb
    if variant == "gray_autocontrast":
        return ImageOps.autocontrast(ImageOps.grayscale(rgb), cutoff=1).convert("RGB")
    if variant == "nearest_2x":
        return rgb.resize((rgb.width * 2, rgb.height * 2), Image.Resampling.NEAREST)
    raise ValueError("unknown variant")


def summarize(records):
    metrics = {}
    keyed = defaultdict(dict)
    for row in records:
        keyed[(row["review_id"], row["crop_id"])][row["variant"]] = row
    for variant in VARIANTS:
        metrics[variant] = {}
        for split in ("train", "val"):
            group = [r for r in records if r["variant"] == variant and r["split"] == split]
            if not group:
                raise ValueError("missing split or variant")
            count = sum(r["prediction"] == r["reference"] for r in group)
            metrics[variant][split] = {"correct": count, "total": len(group)}
    changes = {}
    for variant in VARIANTS[1:]:
        gains, losses = [], []
        for (rid, cid), cases in keyed.items():
            if set(cases) != set(VARIANTS):
                raise ValueError("missing predictions")
            original = cases["original"]
            candidate = cases[variant]
            was = original["prediction"] == original["reference"]
            now = candidate["prediction"] == candidate["reference"]
            if was != now:
                (gains if now else losses).append({"review_id": rid, "crop_id": cid,
                                                    "split": candidate["split"]})
        changes[variant] = {"improved": gains, "regressed": losses}
    return metrics, changes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    root = args.root.resolve()
    samples = load_samples(root)  # verify before loading GPU model or making output
    out = args.out.resolve()
    if out.is_relative_to(root) or out.exists():
        raise ValueError("output must be a new directory outside the input package")
    out.mkdir(parents=True, exist_ok=False)

    from paddleocr import TextRecognition
    model = TextRecognition(model_name="PP-OCRv5_mobile_rec", device="gpu:0")
    records = []
    for n, sample in enumerate(samples, 1):
        with Image.open(sample["image_path"]) as source:
            source.load()
            for variant in VARIANTS:
                variant_dir = out / "images" / variant
                variant_dir.mkdir(parents=True, exist_ok=True)
                dest = variant_dir / f"{n:04d}.png"
                preprocess(source, variant).save(dest)
                result = next(iter(model.predict(input=str(dest), batch_size=1)))
                data = result.json["res"]
                records.append({
                    "review_id": sample["review_id"], "crop_id": sample["crop_id"],
                    "split": sample["split"], "variant": variant,
                    "reference": sample["reference"], "prediction": data["rec_text"],
                    "confidence": float(data["rec_score"]),
                    "source_sha256": sample["source_sha256"]})
        print(f"{n}/{len(samples)} complete", flush=True)

    metrics, changes = summarize(records)
    report = {
        "status": "completed", "scope": "provisional_loader_smoke_only",
        "dataset_frozen": False, "formal_v0_result": False,
        "model": "cached_official_PP-OCRv5_mobile_rec",
        "trained_new_model": False, "detector_inference_performed": False,
        "source_manifest_sha256": file_hash(root / "manifest.json"),
        "variants": list(VARIANTS), "regions": len(samples),
        "metrics": metrics, "changes": changes, "records": records}
    with (out / "report.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("===== OCR PROVISIONAL PREPROCESS PROBE =====")
    for variant in VARIANTS:
        a, b = metrics[variant]["train"], metrics[variant]["val"]
        print(f"{variant}: train {a['correct']}/{a['total']} | val {b['correct']}/{b['total']}")
        if variant != "original":
            print(f"  gains={len(changes[variant]['improved'])} losses={len(changes[variant]['regressed'])}")
    print("Report:", out / "report.json")
    print("OCR PREPROCESS PROBE: PASS")


if __name__ == "__main__":
    main()
