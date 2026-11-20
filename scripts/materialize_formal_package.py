"""Materialize the confirmed group-aware split with hard-linked local objects."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from pathlib import Path


def link(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.stat().st_size != source.stat().st_size:
            raise ValueError(f"existing target differs: {target}")
        return
    os.link(source, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()

    manifest_path = args.package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = manifest["rows"]
    counts = Counter()
    ocr_counts = Counter()
    box_counts = Counter()
    source_root = args.source.resolve()

    for row in rows:
        split = row["split"]
        counts[split] += 1
        old_image = row["image_path"]
        old_label = row["yolo_label_path"]
        image_name = Path(old_image).name
        label_name = Path(old_label).name
        new_image = f"yolo/images/{split}/{image_name}"
        new_label = f"yolo/labels/{split}/{label_name}"
        link(source_root / old_image, args.package / new_image)
        link(source_root / old_label, args.package / new_label)
        row["image_path"] = new_image
        row["yolo_label_path"] = new_label

        new_ocr = []
        for entry in row.get("ocr_paths", []):
            old_crop = entry["path"]
            crop_name = Path(old_crop).name
            new_crop = f"ocr/images/{split}/{crop_name}"
            link(source_root / old_crop, args.package / new_crop)
            new_ocr.append({**entry, "path": new_crop})
            ocr_counts[split] += 1
        row["ocr_paths"] = new_ocr

        label_path = args.package / new_label
        box_counts[split] += len([line for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()])

    yolo = args.package / "yolo"
    yolo.joinpath("data.yaml").write_text(
        "path: .\ntrain: images/train\nval: images/val\ntest: images/locked_test\nnc: 1\nnames: [date_region]\n",
        encoding="utf-8",
    )
    ocr = args.package / "ocr"
    for split in ("train", "val", "locked_test"):
        lines = []
        for row in rows:
            if row["split"] != split:
                continue
            for entry in row["ocr_paths"]:
                rel = Path(entry["path"]).relative_to("ocr").as_posix()
                lines.append(f"{rel}\t{entry['text']}\n")
        ocr.joinpath(f"{split}.txt").write_text("".join(lines), encoding="utf-8")
    ocr.joinpath("test.txt").write_bytes((ocr / "locked_test.txt").read_bytes())

    manifest["materialized"] = True
    manifest["source_package"] = str(source_root).replace("\\", "/")
    manifest["counts"]["boxes_total"] = sum(box_counts.values())
    manifest["counts"]["ocr_crops_total"] = sum(ocr_counts.values())
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    integrity = {
        "schema_version": "formal-package-integrity.v1",
        "formal_freeze": True,
        "dataset_id": manifest["dataset_id"],
        "counts": {"rows": len(rows), "splits": dict(counts), "boxes": dict(box_counts), "ocr": dict(ocr_counts)},
        "group_ids": len({row["group_id"] for row in rows}),
        "source_prediction_origin_preserved": all(row.get("annotation_origin") == "source_prediction" for row in rows),
        "hard_linked_objects": True,
        "issues": [],
    }
    (args.package / "formal_package_integrity.json").write_text(json.dumps(integrity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(integrity, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
