"""Stage DateLoop contract artifacts inside an already-reviewed dataset build."""

import hashlib
import json
import re
from collections import Counter
from pathlib import PurePosixPath

if __package__:
    from .check_review_readiness import read_csv
    from .refresh_ocr_review import unique_index
    from .verify_published_dataset import write_inventory
else:
    from check_review_readiness import read_csv
    from refresh_ocr_review import unique_index
    from verify_published_dataset import write_inventory


LOCK_FIELDS = ("sample_id", "group_id", "image_sha256", "annotation_sha256")
VERSION_FIELDS = ("dataset_id", "parent_dataset_id", "created_at", "split_policy_version", "label_config_version")
REGISTRY_FIELDS = {"review_id", "sample_id", "annotation_id", "annotator_id", "source"}
SOURCES = ("initial_self_capture", "public_dataset", "online_feedback", "synthetic")


def canonical_json(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def schema_validators(directory, *, require_preannotation_source=True):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource

    names = ("common", "annotation", "manifest", "dataset_version")
    schemas = {name: json.loads((directory / f"{name}.schema.json").read_bytes()) for name in names}
    if require_preannotation_source and "preannotation_source" not in schemas["annotation"]["properties"]:
        raise ValueError("annotation schema must support preannotation_source from PR #12")
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas.values())
    return {name: Draft202012Validator(schemas[name], registry=registry, format_checker=FormatChecker())
            for name in names if name != "common"}


def validate(validator, document, name):
    first = next(validator.iter_errors(document), None)
    if first is not None:
        location = ".".join(map(str, first.absolute_path)) or "root"
        raise ValueError(f"{name} violates contract at {location}: {first.validator}")


def source_rows(path, export_sha256):
    if path is None:
        return {}
    document = json.loads(path.read_bytes())
    if document["status"] != "source_provenance_only" or document["export_sha256"] != export_sha256:
        raise ValueError("source provenance refers to a different Label Studio export")
    rows = unique_index(document["rows"], lambda row: row["review_id"])
    if len(rows) != document["count"]:
        raise ValueError("source provenance count does not match its rows")
    return rows


def make_annotation(row, annotation, platform, source_row, config):
    rid = row["review_id"]
    if "parent_prediction" not in annotation:
        raise ValueError(f"missing Label Studio prediction origin: {rid}")
    preannotated = annotation["parent_prediction"] is not None
    if preannotated != (source_row is not None):
        raise ValueError(f"source provenance does not match annotation origin: {rid}")
    boxes, transcripts = [], []
    regions = {region["id"]: region for region in annotation["result"] if region["type"] == "rectanglelabels"}
    for index, crop in enumerate(row["ocr_paths"]):
        region = regions[crop["region_id"]]
        width, height = region["original_width"], region["original_height"]
        value = region["value"]
        x, y, w, h = (value[key] for key in ("x", "y", "width", "height"))
        boxes.append({"x1": x * width / 100, "y1": y * height / 100,
                      "x2": min(width, (x + w) * width / 100), "y2": min(height, (y + h) * height / 100),
                      "label": "date_region"})
        transcripts.append({"box_index": index, "raw_text": crop["text"],
                            "normalize_rule_version": config["normalize_rule_version"]})
    content = {"sample_id": platform["sample_id"], "boxes": boxes, "ocr": transcripts,
               "label_config_version": config["label_config_version"]}
    document = {**content, "schema_version": "v1", "annotation_id": platform["annotation_id"],
                "annotator_id": platform["annotator_id"], "created_at": annotation["created_at"],
                "review_status": "accepted", "origin": "preannotated" if preannotated else "manual",
                "annotation_sha256": digest(canonical_json(content))}
    if source_row is not None:
        source = source_row["preannotation_source"]
        if (source_row["label_studio_annotation_id"] != annotation["id"]
                or source["record_key"] != PurePosixPath(row["archive_path"]).name
                or platform["source"] != "public_dataset"):
            raise ValueError(f"source provenance identity mismatch: {rid}")
        document["preannotation_source"] = source
    return document


def compare_previous(config, locked, previous_path):
    parent = config["parent_dataset_id"]
    expected = config.get("previous_locked_list_sha256")
    if parent is None:
        if expected or previous_path is not None:
            raise ValueError("previous formal lock requires parent_dataset_id")
        return
    if not expected or previous_path is None:
        raise ValueError("provide the previous formal locked list and its independently recorded SHA-256")
    prior_bytes = previous_path.read_bytes()
    if digest(prior_bytes) != expected:
        raise ValueError("previous formal locked list SHA-256 does not match")
    prior = json.loads(prior_bytes)
    if prior["dataset_id"] != parent or prior["rows"] != locked:
        raise ValueError("formal locked test membership or content changed")


def stage_publication(stage, local, tasks, args):
    config = json.loads(args.publication_config.read_bytes())
    prefix = config["s3_prefix"].rstrip("/")
    if not re.fullmatch(r"s3://[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9_./-]+", prefix):
        raise ValueError("invalid dataset S3 prefix")
    if any(part in ("", ".", "..") for part in prefix[5:].split("/")) or not prefix.endswith("/" + config["dataset_id"]):
        raise ValueError("S3 prefix must end with the dataset_id and contain valid path segments")
    if config["parent_dataset_id"] == config["dataset_id"]:
        raise ValueError("dataset_id must differ from parent_dataset_id")
    validators = schema_validators(args.contracts_dir)
    ids = unique_index(read_csv(args.platform_ids, REGISTRY_FIELDS), lambda row: row["review_id"])
    local_rows = {row["review_id"]: row for row in local["rows"]}
    if ids.keys() != local_rows.keys():
        raise ValueError("platform registry coverage does not match the reviewed dataset")
    for field in ("sample_id", "annotation_id"):
        unique_index(ids.values(), lambda row: row[field])
    provenance = source_rows(args.source_provenance, "sha256:" + local["detection_export_sha256"])
    if provenance.keys() - local_rows.keys() - local.get("excluded_images", {}).keys():
        raise ValueError("source provenance contains unknown reviews")

    out = stage / "publication"
    (out / "annotations").mkdir(parents=True)
    manifest_rows = []
    composition = Counter({source: 0 for source in SOURCES})
    for task in tasks:
        rid = task["data"]["review_id"]
        row, platform = local_rows[rid], ids[rid]
        source = platform["source"]
        if source not in SOURCES or (row["split"] == "locked_test" and source not in SOURCES[:2]):
            raise ValueError(f"invalid source for split: {rid}")
        composition[source] += 1
        active = next(a for a in task["annotations"] if a.get("was_cancelled") is False)
        document = make_annotation(row, active, platform, provenance.get(rid), config)
        validate(validators["annotation"], document, "annotation")
        path = f"annotations/{document['annotation_id']}.json"
        (out / path).write_bytes(canonical_json(document))
        manifest_rows.append({**{field: document[field] for field in ("sample_id", "annotation_id", "annotation_sha256")},
                              "group_id": row["group_id"], "split": row["split"],
                              "image_uri": f"{prefix}/{row['image_path']}", "image_sha256": "sha256:" + row["image_sha256"],
                              "annotation_uri": f"{prefix}/{path}"})

    version = {"schema_version": "v1", **{key: config[key] for key in VERSION_FIELDS}}
    manifest_rows.sort(key=lambda row: row["sample_id"])
    manifest = {**version, "rows": manifest_rows}
    validate(validators["manifest"], manifest, "manifest")
    manifest_bytes = canonical_json(manifest)
    locked = [{key: row[key] for key in LOCK_FIELDS} for row in manifest_rows if row["split"] == "locked_test"]
    compare_previous(config, locked, args.previous_formal_locked_list)
    lock_bytes = canonical_json({"dataset_id": version["dataset_id"], "rows": locked})
    counts = {key: local["counts"][key] for key in ("total", "train", "val", "locked_test")}
    dataset_version = {**version, "dataset_alias": local["dataset_alias"], "counts": {**counts, "candidate_pool": 0},
                       "source_composition": dict(composition), "manifest_uri": prefix + "/manifest.json",
                       "manifest_sha256": digest(manifest_bytes), "frozen": False, "created_by": config["created_by"]}
    validate(validators["dataset_version"], dataset_version, "dataset version")
    (out / "manifest.json").write_bytes(manifest_bytes)
    (out / "locked_test_list.json").write_bytes(lock_bytes)
    (out / "locked_test_list.json.sha256").write_bytes(
        (digest(lock_bytes).removeprefix("sha256:") + "  locked_test_list.json\n").encode("ascii")
    )
    (out / "dataset_version_draft.json").write_bytes(canonical_json(dataset_version))
    write_inventory(stage, dataset_version)
