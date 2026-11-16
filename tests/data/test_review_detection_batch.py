import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.check_review_readiness import DETECTION_FIELDS
from scripts.review_detection_batch import load_snapshot, merge, prepare


def write_table(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


class DetectionReviewBatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.index, self.export = root / "image_index.csv", root / "tasks.json"
        (root / "images").mkdir()
        (root / "images/a.jpg").write_bytes(b"local image fixture")
        index = [{"review_id": "a", "archive_path": "archive/a.jpg", "image_file": "a.jpg"}]
        write_table(self.index, tuple(index[0]), index)
        self.region = {"id": "b0001", "type": "rectanglelabels", "value": {
            "x": 5, "y": 6, "width": 20, "height": 3, "rectanglelabels": ["date_region"],
        }}
        self.tasks = [{"id": 8, "project": 1, "data": {"review_id": "a", "source_image": "archive/a.jpg"},
                       "annotations": [{"id": 9, "was_cancelled": False, "result": [self.region]}]}]
        self.export.write_text(json.dumps(self.tasks), encoding="utf-8")

    def test_packet_links_local_image_and_escapes_private_notes(self):
        ids, notes, output = (self.root / name for name in ("ids.txt", "notes.json", "packet.html"))
        ids.write_text("a\n", encoding="ascii")
        notes.write_text(json.dumps({"a": "<check the date>"}), encoding="utf-8")
        args = SimpleNamespace(image_index=self.index, export=self.export, review_ids=ids, notes=notes,
                               output=output, port=8080)
        self.assertEqual(prepare(args), 1)
        html = output.read_text(encoding="utf-8")
        self.assertIn('"image":"images/a.jpg"', html)
        self.assertIn('"boxes":[[5,6,20,3]]', html)
        self.assertIn('"note":"\\u003ccheck the date>"', html)
        self.assertIn('/projects/1/data?task=8', html)

    def test_merge_accepts_bound_approval_and_rejects_same_id_edited_result(self):
        _, records = load_snapshot(self.index, self.export)
        annotation_id, result_hash = records["a"]
        row = {"review_id": "a", "annotation_id": annotation_id, "result_sha256": result_hash,
               "review_status": "unreviewed", "reviewer": "", "reviewed_at": "", "notes": "keep"}
        prior, batch, output = (self.root / name for name in ("prior.csv", "batch.csv", "full.csv"))
        write_table(prior, (*DETECTION_FIELDS, "notes"), [row])
        accepted = dict(row, review_status="accepted", reviewer="reviewer-a", reviewed_at="2026-11-15T00:00:00Z")
        write_table(batch, (*DETECTION_FIELDS, "notes"), [accepted])
        args = SimpleNamespace(image_index=self.index, export=self.export, review_log=prior,
                               batch_csv=batch, output=output)
        self.assertEqual(merge(args), 1)
        with output.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(list(csv.DictReader(stream)), [accepted])
        self.region["value"]["x"] = 6
        self.export.write_text(json.dumps(self.tasks), encoding="utf-8")
        args.output = self.root / "rejected.csv"
        with self.assertRaisesRegex(ValueError, "different annotation or result"):
            merge(args)
        self.assertFalse(args.output.exists())
