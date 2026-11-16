"""Bind Products-Real predictions to a current Label Studio review export."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

if __package__:
    from .check_review_readiness import read_exclusions, retained_images
    from .refresh_ocr_review import unique_index
    from .stage_dataset_publication import canonical_json, digest
else:
    from check_review_readiness import read_exclusions, retained_images
    from refresh_ocr_review import unique_index
    from stage_dataset_publication import canonical_json, digest


def prediction_result(prediction):
    return [{key: value for key, value in region.items() if key != "origin"}
            for region in prediction["result"]]


def prepare(archive_path, archive_audit, import_path, export_path, exclusions=()):
    expected = json.loads(archive_audit.read_bytes())["archive_sha256"]
    with archive_path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError("archive SHA-256 differs from the source audit")
    original = unique_index(json.loads(import_path.read_bytes()), lambda task: task["data"]["review_id"])
    original = retained_images(original, exclusions)
    export_bytes = export_path.read_bytes()
    tasks = unique_index(json.loads(export_bytes), lambda task: task["data"]["review_id"])
    results = []
    with ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        label_sources = {}
        for split in ("train", "evaluation"):
            member = f"Products-Real/{split}/annotations.json"
            raw = archive.read(member)
            label_sources[split] = (member, digest(raw), json.loads(raw))
        for rid, task in sorted(tasks.items()):
            if rid in exclusions:
                continue
            active = [a for a in task["annotations"] if a.get("was_cancelled") is False]
            if len(active) != 1 or "parent_prediction" not in active[0]:
                raise ValueError(f"expected one active annotation with origin metadata: {rid}")
            annotation = active[0]
            parent = annotation["parent_prediction"]
            if parent is None:
                continue
            source = task["data"]["source_image"]
            parts = PurePosixPath(source).parts
            imported = original[rid]
            bound_prediction = annotation["prediction"]
            if (len(parts) != 4 or parts[0] != "Products-Real" or parts[2] != "images" or source not in names
                    or imported["data"]["source_image"] != source or bound_prediction["id"] != parent
                    or len(imported["predictions"]) != 1):
                raise ValueError(f"prediction source identity mismatch: {rid}")
            original_prediction = imported["predictions"][0]
            if (original_prediction["model_version"] != "source-unreviewed"
                    or bound_prediction["model_version"] != "source-unreviewed"
                    or prediction_result(bound_prediction) != prediction_result(original_prediction)):
                raise ValueError(f"active annotation does not reference the original imported prediction: {rid}")
            member, member_sha, source_records = label_sources[parts[1]]
            if parts[3] not in source_records:
                raise ValueError(f"source annotation record is absent: {rid}")
            results.append({"review_id": rid, "label_studio_annotation_id": annotation["id"],
                            "preannotation_source": {"archive_sha256": "sha256:" + actual,
                                "annotation_path": member, "annotation_sha256": member_sha, "record_key": parts[3]}})
    return {"status": "source_provenance_only", "export_sha256": digest(export_bytes),
            "count": len(results), "rows": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("archive", "archive-audit", "import-tasks", "detection-export", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--excluded-images", type=Path, help="CSV of images explicitly excluded by a reviewer")
    args = parser.parse_args()
    try:
        report = prepare(args.archive, args.archive_audit, args.import_tasks, args.detection_export,
                         read_exclusions(args.excluded_images))
        with args.output.open("xb") as stream:
            stream.write(canonical_json(report))
    except (OSError, KeyError, TypeError, ValueError, BadZipFile) as exc:
        parser.exit(1, f"Source provenance generation failed: {exc}\n")
    print(f"Mapped {report['count']} Products-Real predictions to the export.")


if __name__ == "__main__":
    main()
