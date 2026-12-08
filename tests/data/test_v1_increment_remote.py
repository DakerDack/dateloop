"""Synthetic, offline tests for exact child-prefix membership and bounded GETs."""

import hashlib
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import v1_increment_remote as remote


class FakeResponse:
    def __init__(self, payload, stream_error=False):
        self.payload = payload
        self.stream_error = stream_error
        self.closed = False
        self.released = False

    def stream(self, chunk_size, decode_content=False):
        if self.stream_error:
            raise OSError("private failure detail must not enter the report")
        yield self.payload

    def close(self):
        self.closed = True

    def release_conn(self):
        self.released = True


class FakeClient:
    def __init__(self, listings, payloads):
        self.listings = list(listings)
        self.payloads = payloads
        self.events = []
        self.responses = []
        self.stream_error_key = None

    def list_objects(self, bucket, *, prefix, recursive):
        self.events.append(("list", bucket, prefix, recursive))
        listing = self.listings.pop(0)
        if isinstance(listing, Exception):
            raise listing
        return iter(listing)

    def get_object(self, bucket, key):
        self.events.append(("get", bucket, key))
        payload = self.payloads[key]
        if isinstance(payload, Exception):
            raise payload
        response = FakeResponse(payload, stream_error=key == self.stream_error_key)
        self.responses.append(response)
        return response


class V1IncrementRemoteTests(unittest.TestCase):
    def setUp(self):
        self.bucket = "synthetic-private"
        self.prefix = "datasets/synthetic-child"
        names = ["manifest.json", "locked_test_list.json", "train-additions/ocr/train.txt"]
        for number in range(8):
            names.extend((f"annotations/ann_{number}.json",
                          f"train-additions/yolo/images/train/new_{number}.jpg",
                          f"train-additions/yolo/labels/train/new_{number}.txt"))
        names.extend(f"train-additions/ocr/images/new_{number}.png" for number in range(9))
        self.objects = {name: "sha256:" + hashlib.sha256(name.encode()).hexdigest() for name in names}
        self.payloads = {self.prefix + "/" + name: name.encode() for name in names}
        self.keys = list(self.payloads)
        self.entries = [SimpleNamespace(object_name=key, is_dir=False) for key in self.keys]

    def client(self, before=None, after=None):
        return FakeClient([self.entries if before is None else before,
                           self.entries if after is None else after], self.payloads.copy())

    def verify(self, client, **kwargs):
        return remote.verify_remote_increment(client, kwargs.get("bucket", self.bucket),
                                              kwargs.get("prefix", self.prefix),
                                              kwargs.get("objects", self.objects))

    def assert_failed(self, report, reason):
        self.assertEqual(report["status"], "remote_increment_failed")
        self.assertTrue(any(reason in error["reason"] for error in report["errors"]), report)

    def assert_no_get(self, client):
        self.assertFalse(any(event[0] == "get" for event in client.events))

    def test_pass_lists_exact_prefix_before_and_after_only_reviewed_gets(self):
        client = self.client(after=reversed(self.entries))
        original = self.objects.copy()
        report = self.verify(client)
        self.assertEqual(report["status"], "remote_increment_pass")
        for field in ("remote_objects_verified", "prefix_objects_expected", "prefix_objects_verified",
                      "prefix_objects_verified_before", "prefix_objects_verified_after"):
            self.assertEqual(report[field], 36)
        self.assertEqual(report["errors"], [])
        expected_listing = ("list", self.bucket, self.prefix + "/", True)
        self.assertEqual(client.events[0], expected_listing)
        self.assertEqual(client.events[-1], expected_listing)
        self.assertEqual(len(client.events), 38)
        self.assertEqual({event[2] for event in client.events[1:-1]}, set(self.keys))
        self.assertTrue(all(response.closed and response.released for response in client.responses))
        self.assertEqual(self.objects, original)
        # The metadata seal is read; no inherited image, annotation, or locked sample is requested.
        self.assertTrue(all(key.startswith(self.prefix + "/") for key in self.keys))

    def test_missing_before_get_fails_without_any_get(self):
        client = self.client(before=self.entries[:-1])
        report = self.verify(client)
        self.assert_failed(report, "missing_object")
        self.assertEqual(report["prefix_objects_verified"], 0)
        self.assert_no_get(client)

    def test_unexpected_before_get_is_not_fetched_or_exposed(self):
        unexpected = self.prefix + "/private-unreviewed-locked-sample.jpg"
        client = self.client(before=self.entries + [SimpleNamespace(object_name=unexpected)])
        report = self.verify(client)
        self.assert_failed(report, "unexpected_objects")
        self.assertNotIn(unexpected, json.dumps(report))
        self.assert_no_get(client)

    def test_duplicate_before_get_is_rejected_even_with_same_membership(self):
        client = self.client(before=self.entries + [self.entries[0]])
        report = self.verify(client)
        self.assert_failed(report, "duplicate_objects")
        self.assert_no_get(client)

    def test_wrong_prefix_and_sibling_prefix_are_rejected_without_gets(self):
        for wrong in ("datasets/synthetic-parent/locked_test/image.jpg",
                      self.prefix + "-sibling/manifest.json"):
            with self.subTest(wrong=wrong):
                client = self.client(before=self.entries + [SimpleNamespace(object_name=wrong)])
                report = self.verify(client)
                self.assert_failed(report, "wrong_prefix_objects")
                self.assertNotIn(wrong, json.dumps(report))
                self.assert_no_get(client)

    def test_directory_markers_and_invalid_entries_fail_closed(self):
        for entry in (SimpleNamespace(object_name=self.keys[0], is_dir=True),
                      SimpleNamespace(object_name=None), "not-a-listing-object"):
            with self.subTest(entry=entry):
                client = self.client(before=self.entries + [entry])
                self.assert_failed(self.verify(client), "invalid_listing_entries")
                self.assert_no_get(client)

    def test_listing_permission_error_is_sanitized_and_does_not_get(self):
        client = self.client(before=PermissionError("private endpoint and token"))
        report = self.verify(client)
        self.assert_failed(report, "listing_failed (PermissionError)")
        self.assertNotIn("private endpoint and token", json.dumps(report))
        self.assert_no_get(client)

    def test_incomplete_listing_fails_even_after_all_expected_entries_were_yielded(self):
        def incomplete():
            yield from self.entries
            raise OSError("failed lazy pagination with sensitive content")

        client = self.client(before=incomplete())
        report = self.verify(client)
        self.assert_failed(report, "listing_failed (OSError)")
        self.assertEqual(report["prefix_objects_verified_before"], 0)
        self.assert_no_get(client)

    def test_post_get_missing_extra_duplicate_or_wrong_prefix_fails(self):
        cases = ((self.entries[:-1], "missing_object"),
                 (self.entries + [SimpleNamespace(object_name=self.prefix + "/unexpected.bin")], "unexpected_objects"),
                 (self.entries + [self.entries[0]], "duplicate_objects"),
                 (self.entries + [SimpleNamespace(object_name="other-prefix/private.bin")], "wrong_prefix_objects"))
        for after, reason in cases:
            with self.subTest(reason=reason):
                client = self.client(after=after)
                report = self.verify(client)
                self.assert_failed(report, reason)
                self.assertEqual(report["remote_objects_verified"], 36)
                self.assertEqual(report["prefix_objects_verified_before"], 36)
                self.assertEqual(report["prefix_objects_verified_after"], 0)
                self.assertEqual(report["prefix_objects_verified"], 0)
                self.assertEqual(client.events[-1][0], "list")

    def test_post_get_listing_failure_or_incomplete_result_fails(self):
        def incomplete():
            yield from self.entries
            raise OSError("pagination failed")

        for after in (PermissionError("denied"), incomplete()):
            with self.subTest(after=type(after).__name__):
                client = self.client(after=after)
                report = self.verify(client)
                self.assert_failed(report, "listing_failed")
                self.assertEqual(report["remote_objects_verified"], 36)
                self.assertEqual(report["prefix_objects_verified"], 0)

    def test_hash_mismatch_still_performs_second_listing(self):
        client = self.client()
        client.payloads[self.keys[0]] = b"different bytes"
        report = self.verify(client)
        self.assert_failed(report, "sha256_mismatch")
        self.assertEqual(report["remote_objects_verified"], 35)
        self.assertEqual(report["prefix_objects_verified"], 36)
        self.assertEqual(client.events[-1][0], "list")

    def test_failed_get_or_stream_is_sanitized_closed_and_followed_by_listing(self):
        for failure in ("get", "stream"):
            with self.subTest(failure=failure):
                client = self.client()
                if failure == "get":
                    client.payloads[self.keys[0]] = PermissionError("private failure detail")
                else:
                    client.stream_error_key = self.keys[0]
                report = self.verify(client)
                self.assert_failed(report, "read_failed")
                self.assertNotIn("private failure detail", json.dumps(report))
                self.assertEqual(report["remote_objects_verified"], 35)
                self.assertTrue(all(response.closed and response.released for response in client.responses))
                self.assertEqual(client.events[-1][0], "list")

    def test_unexpected_hash_helper_error_still_checks_post_get_membership(self):
        client = self.client()
        with patch.object(remote, "verify_object_hashes", side_effect=RuntimeError("private detail")):
            report = self.verify(client)
        self.assert_failed(report, "verification_failed (RuntimeError)")
        self.assertEqual([event[0] for event in client.events], ["list", "list"])
        self.assertNotIn("private detail", json.dumps(report))

    def test_incomplete_hash_helper_result_cannot_pass(self):
        client = self.client()
        with patch.object(remote, "verify_object_hashes", return_value=({}, [])):
            report = self.verify(client)
        self.assert_failed(report, "incomplete_verification")

    def test_invalid_prefix_or_bucket_never_reaches_storage(self):
        for value in ("", "/datasets/child", "datasets/../parent", "datasets//child", "datasets/child/",
                      "s3://bucket/datasets/child", "datasets\\child", "datasets/child?token=private"):
            with self.subTest(prefix=value):
                client = self.client()
                self.assert_failed(self.verify(client, prefix=value), "invalid_increment_scope")
                self.assertEqual(client.events, [])
        client = self.client()
        self.assert_failed(self.verify(client, bucket="bad/bucket"), "invalid_increment_scope")
        self.assertEqual(client.events, [])

    def test_invalid_or_empty_object_mapping_never_reaches_storage(self):
        digest = next(iter(self.objects.values()))
        for objects in ({}, [], {"../parent/locked_test.jpg": digest}, {"/absolute": digest},
                        {"train-additions//image.jpg": digest}, {"image.jpg": "invalid"},
                        {"image.jpg": "0" * 64}, {"image.jpg": None}):
            with self.subTest(objects=objects):
                client = self.client()
                report = self.verify(client, objects=objects)
                self.assertEqual(report["status"], "remote_increment_failed")
                self.assertEqual(client.events, [])


if __name__ == "__main__":
    unittest.main()
