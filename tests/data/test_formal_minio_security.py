"""Formal storage defaults fail closed; all object access here is mocked."""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import upload_formal_minio_put_object as uploader
from scripts import verify_formal_minio_put_object as formal_verifier
from scripts import verify_published_dataset as publisher


class FormalMinioSecurityTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.dataset_id = "ds_" + "0" * 26
        self.inventory = self.root / "inventory.json"
        self.inventory.write_text(json.dumps({
            "dataset_id": self.dataset_id,
            "object_prefix": "s3://private-data/datasets/" + self.dataset_id,
            "files": [{"path": "one.bin", "bytes": 1, "sha256": "0" * 64},
                      {"path": "two.bin", "bytes": 1, "sha256": "1" * 64}],
        }), encoding="utf-8")

    def upload_args(self, *extra):
        return ["--package", str(self.root), "--inventory", str(self.inventory),
                "--endpoint", "https://objects.example.test", "--bucket", "private-data",
                "--receipt", str(self.root / "receipt.json"), *extra]

    def test_explicit_endpoint_defaults_to_https_and_rejects_insecure_forms(self):
        for endpoint in ("objects.example.test:9443", "https://objects.example.test:9443/"):
            self.assertEqual(publisher.https_endpoint(endpoint), "objects.example.test:9443")
        for endpoint in (None, "", "http://objects.example.test", "ftp://objects.example.test",
                         "https://user:password@objects.example.test", "https://objects.example.test/path",
                         "https://objects.example.test?token=abc", "https://objects.example.test#fragment",
                         "https://objects.example.test:99999"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                publisher.https_endpoint(endpoint)
        for secure in ("false", "0", "", "invalid"):
            with self.subTest(secure=secure), self.assertRaises(ValueError):
                publisher.https_endpoint("objects.example.test", secure)
        self.assertEqual(publisher.https_endpoint("objects.example.test", "true"), "objects.example.test")

    def test_upload_default_covers_full_inventory(self):
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(io.StringIO()), \
                patch.object(uploader, "upload_one", return_value={"mocked": True}) as upload:
            self.assertEqual(uploader.main(self.upload_args()), 0)
        receipt = json.loads((self.root / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(upload.call_count, 2)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["scope"], "full_inventory")
        self.assertEqual(receipt["requested_objects"], receipt["inventory_objects"])
        self.assertFalse(receipt["smoke_only"])
        self.assertTrue(receipt["full_upload_completed"])

    def test_smoke_receipt_never_claims_full_upload_even_if_limit_covers_all(self):
        for limit, expected in ((1, 1), (99, 2)):
            with self.subTest(limit=limit), patch.dict(os.environ, {}, clear=True), \
                    redirect_stdout(io.StringIO()), \
                    patch.object(uploader, "upload_one", return_value={"mocked": True}) as upload:
                self.assertEqual(uploader.main(self.upload_args("--smoke-count", str(limit))), 0)
            receipt = json.loads((self.root / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(upload.call_count, expected)
            self.assertEqual(receipt["status"], "smoke_passed")
            self.assertEqual(receipt["scope"], "smoke_only")
            self.assertTrue(receipt["smoke_only"])
            self.assertFalse(receipt["full_upload_completed"])

    def test_failed_full_upload_does_not_mark_complete(self):
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(io.StringIO()), \
                patch.object(uploader, "upload_one", side_effect=RuntimeError("mock failure")):
            self.assertEqual(uploader.main(self.upload_args()), 1)
        receipt = json.loads((self.root / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "failed")
        self.assertFalse(receipt["full_upload_completed"])

    def test_remote_commands_reject_missing_endpoint_before_reading_inventory(self):
        missing = str(self.root / "absent.json")
        for module, args in ((formal_verifier, ["--inventory", missing]), (publisher, [missing]),
                             (uploader, ["--inventory", missing, "--bucket", "private-data"])):
            with self.subTest(module=module.__name__), patch.dict(os.environ, {}, clear=True), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                module.main(args)

    def test_uploader_rejects_http_false_tls_and_negative_smoke_before_upload(self):
        cases = [({}, self.upload_args("--endpoint", "http://objects.example.test")),
                 ({"MINIO_SECURE": "false"}, self.upload_args()),
                 ({}, self.upload_args("--smoke-count", "-1"))]
        for environment, args in cases:
            with self.subTest(args=args), patch.dict(os.environ, environment, clear=True), \
                    patch.object(uploader, "upload_one") as upload, redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                uploader.main(args)
            upload.assert_not_called()

    def test_remote_verifiers_reject_http_and_disabled_tls_before_inventory_reads(self):
        missing = str(self.root / "absent.json")
        for module, base in ((formal_verifier, ["--inventory", missing]), (publisher, [missing])):
            for environment, endpoint in (({}, "http://objects.example.test"),
                                          ({"MINIO_SECURE": "false"}, "https://objects.example.test")):
                with self.subTest(module=module.__name__, endpoint=endpoint), \
                        patch.dict(os.environ, environment, clear=True), redirect_stderr(io.StringIO()), \
                        self.assertRaises(SystemExit):
                    module.main([*base, "--endpoint", endpoint])

    def test_formal_verification_uses_only_explicit_https_endpoint(self):
        payload = b"fixture"
        document = json.loads(self.inventory.read_text(encoding="utf-8"))
        document["files"] = [{"path": "local.json", "object_path": "annotations/one.json",
                              "sha256": hashlib.sha256(payload).hexdigest()}]
        self.inventory.write_text(json.dumps(document), encoding="utf-8")
        response = Mock()
        response.stream.return_value = [payload]
        client = Mock()
        client.get_object.return_value = response
        constructor = Mock(return_value=client)
        environment = {"MINIO_ENDPOINT": "https://objects.example.test", "MINIO_ACCESS_KEY": "fixture-access",
                       "MINIO_SECRET_KEY": "fixture-secret"}
        output = io.StringIO()
        with patch.dict(os.environ, environment, clear=True), \
                patch.dict(sys.modules, {"minio": SimpleNamespace(Minio=constructor)}), redirect_stdout(output):
            self.assertEqual(formal_verifier.main(["--inventory", str(self.inventory)]), 0)
        self.assertEqual(constructor.call_args.args[0], "objects.example.test")
        self.assertTrue(constructor.call_args.kwargs["secure"])
        client.get_object.assert_called_once_with("private-data", "datasets/" + self.dataset_id + "/annotations/one.json")
        self.assertEqual(json.loads(output.getvalue())["verified"], 1)
        response.close.assert_called_once()
        response.release_conn.assert_called_once()

    def test_published_inventory_local_helpers_need_no_remote_configuration(self):
        payload = b"fixture"
        names = ("manifest.json", "yolo/data.yaml", "ocr/train.txt", "ocr/val.txt", "ocr/test.txt")
        self.inventory.write_text(json.dumps({
            "schema_version": publisher.INVENTORY_SCHEMA,
            "dataset_id": self.dataset_id,
            "manifest_uri": "s3://private-data/datasets/" + self.dataset_id + "/manifest.json",
            "objects": {name: "sha256:" + hashlib.sha256(payload).hexdigest() for name in names},
        }), encoding="utf-8")
        response = Mock()
        response.stream.side_effect = lambda *args, **kwargs: iter([payload])
        client = Mock()
        client.get_object.return_value = response
        with patch.dict(os.environ, {}, clear=True):
            report = publisher.verify_inventory(client, self.inventory)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["objects_verified"], len(names))
        constructor = Mock(return_value=client)
        with patch.dict(os.environ, {}, clear=True), \
                patch.dict(sys.modules, {"minio": SimpleNamespace(Minio=constructor)}), redirect_stdout(io.StringIO()):
            self.assertEqual(publisher.main([str(self.inventory), "--endpoint", "objects.example.test"]), 0)
        self.assertTrue(constructor.call_args.kwargs["secure"])


if __name__ == "__main__":
    unittest.main()
