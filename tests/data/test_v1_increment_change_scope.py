import hashlib
import json
import os
import tempfile
import unittest
from argparse import Namespace
from io import BytesIO
from pathlib import Path

from PIL import Image

from scripts.finalize_v1_active_release import finalize
from scripts.stage_dataset_publication import LOCK_FIELDS, canonical_json, digest
from scripts.verify_v1_active_increment import change_scope


class V1IncrementChangeScopeTests(unittest.TestCase):
    def setUp(self):
        contracts = Path(os.environ.get('DATELOOP_CONTRACT_SCHEMAS', 'contracts/schemas'))
        if not (contracts / 'dataset_version.schema.json').is_file():
            self.skipTest('requires DateLoop contract schemas')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        work = Path(temp.name)
        draft = work / 'child'
        self.objects = draft / 'objects'
        parent_id = 'ds_' + '1' * 26
        child_id = 'ds_' + '2' * 26
        parent_prefix = f's3://fixture-bucket/datasets/{parent_id}'
        child_prefix = f's3://fixture-bucket/datasets/{child_id}'
        parent_meta = {'schema_version': 'v1', 'dataset_id': parent_id, 'parent_dataset_id': None,
                       'created_at': '2026-11-21T01:00:00Z', 'split_policy_version': 'split-v1',
                       'label_config_version': 'labels-v1'}
        child_meta = {**parent_meta, 'dataset_id': child_id, 'parent_dataset_id': parent_id,
                      'created_at': '2026-11-24T01:00:00Z'}
        parent_rows = []
        for i, split in enumerate(('train', 'val', 'locked_test'), 1):
            parent_rows.append(self.row(i, split, parent_prefix, 'unused-image.jpg', digest(str(i).encode())))
        locked_rows = [{key: parent_rows[-1][key] for key in LOCK_FIELDS}]
        parent_manifest = work / 'parent_manifest.json'
        parent_hash = self.write(parent_manifest, {**parent_meta, 'rows': parent_rows})
        parent_lock = work / 'parent_lock.json'
        lock_hash = self.write(parent_lock, {'dataset_id': parent_id, 'rows': locked_rows})
        self.parent_version = work / 'parent_version.json'
        counts = {'total': 3, 'train': 1, 'val': 1, 'locked_test': 1, 'candidate_pool': 0}
        composition = {'initial_self_capture': 0, 'public_dataset': 3, 'online_feedback': 0, 'synthetic': 0}
        parent_version_hash = self.write(self.parent_version, {
            **parent_meta, 'manifest_uri': parent_prefix + '/manifest.json', 'manifest_sha256': parent_hash,
            'counts': counts, 'source_composition': composition, 'frozen': True, 'created_by': 'fixture',
        })
        provenance, listing, child_rows = [], [], parent_rows.copy()
        for i in range(4, 12):
            review_id = f'v1-{i:03d}'
            image = f'yolo/images/train/{review_id}.png'
            label = f'yolo/labels/train/{review_id}.txt'
            buf = BytesIO()
            Image.new('RGB', (100, 100), (i, 0, 0)).save(buf, 'PNG')
            path = 'train-additions/' + image
            image_hash = self.write(self.objects / path, buf.getvalue())
            row = self.row(i, 'train', child_prefix, path, image_hash)
            boxes, ocr, crop_records = [], [], []
            for j in range(2 if i == 4 else 1):
                region_id = str(j)
                region_key = hashlib.sha256(region_id.encode()).hexdigest()[:24]
                crop = f'ocr/images/{review_id}_{region_key}.png'
                crop_hash = self.write(self.objects / ('train-additions/' + crop), buf.getvalue())
                crop_records.append({'path': crop, 'region_id': region_id, 'sha256': crop_hash.removeprefix('sha256:')})
                text = f'2026-03-{i:02d} {j}'
                listing.append(f"{crop.removeprefix('ocr/')}\t{text}\n")
                boxes.append({'x1': 20, 'y1': 30, 'x2': 40, 'y2': 50, 'label': 'date_region'})
                ocr.append({'box_index': j, 'raw_text': text, 'normalize_rule_version': 'date-v0'})
            self.write(self.objects / ('train-additions/' + label), b'0 0.3 0.4 0.2 0.2\n' * len(boxes))
            core = {'sample_id': row['sample_id'], 'boxes': boxes, 'ocr': ocr, 'label_config_version': 'labels-v1'}
            row['annotation_sha256'] = digest(canonical_json(core))
            self.write(self.objects / f"annotations/{row['annotation_id']}.json", {
                'schema_version': 'v1', 'annotation_id': row['annotation_id'], 'annotator_id': 'fixture',
                'origin': 'manual', 'review_status': 'accepted', 'created_at': child_meta['created_at'],
                'annotation_sha256': row['annotation_sha256'], **core,
            })
            child_rows.append(row)
            provenance.append({key: row[key] for key in ('sample_id', 'annotation_id', 'group_id')} | {
                'review_id': review_id, 'image_path': image, 'yolo_label_path': label, 'ocr_crops': crop_records,
            })
        self.write(self.objects / 'train-additions/ocr/train.txt', ''.join(listing).encode())
        manifest_hash = self.write(self.objects / 'manifest.json', {**child_meta, 'rows': child_rows})
        self.write(self.objects / 'locked_test_list.json', {'dataset_id': child_id, 'rows': locked_rows})
        child_counts = {**counts, 'train': 9, 'total': 11}
        self.write(draft / 'dataset_version_draft.json', {
            **child_meta, 'manifest_uri': child_prefix + '/manifest.json', 'manifest_sha256': manifest_hash,
            'counts': child_counts, 'source_composition': {**composition, 'public_dataset': 11},
            'frozen': False, 'created_by': 'fixture',
        })
        self.write(draft / 'private_provenance.json', provenance)
        self.inventory_path = draft / 'increment_inventory_draft.json'
        self.receipt = {
            'schema_version': 'dateloop-v1-active-draft-v1', 'status': 'private_draft', 'frozen': False,
            'uploaded': False, 'parent_dataset_id': parent_id, 'dataset_id': child_id,
            'parent_manifest_sha256': parent_hash, 'parent_version_sha256': parent_version_hash,
            'parent_lock_sha256': lock_hash, 's3_prefix': child_prefix, 'proposed_counts': child_counts,
            'objects': {p.relative_to(self.objects).as_posix(): digest(p.read_bytes())
                        for p in self.objects.rglob('*') if p.is_file()},
        }
        self.args = Namespace(draft=draft, parent_manifest=parent_manifest, parent_version=self.parent_version,
                              parent_lock_list=parent_lock, contracts_dir=contracts,
                              expected_parent_manifest_sha256=parent_hash,
                              expected_parent_version_sha256=parent_version_hash, expected_parent_lock_sha256=lock_hash)
        self.rebind_inventory()

    @staticmethod
    def write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, bytes) else canonical_json(content)
        path.write_bytes(data)
        return digest(data)

    @staticmethod
    def row(number, split, prefix, image_path, image_hash):
        annotation_id = 'ann_' + f'{number:026d}'
        return {'sample_id': 'smp_' + f'{number:026d}', 'annotation_id': annotation_id,
                'split': split, 'group_id': f'group-{number}', 'image_uri': f'{prefix}/{image_path}',
                'image_sha256': image_hash, 'annotation_uri': f'{prefix}/annotations/{annotation_id}.json',
                'annotation_sha256': digest(f'annotation-{number}'.encode())}

    def rebind_inventory(self):
        self.args.expected_inventory_sha256 = self.write(self.inventory_path, self.receipt)

    def test_validates_all_36_keys_without_parent_or_locked_test_sample_objects(self):
        _, _, objects, scope = change_scope(self.args)
        self.assertEqual(len(objects), 36)
        self.assertEqual(scope['increment_objects_verified_local'], 36)
        self.assertEqual(scope['parent_rows_preserved'], 3)
        self.assertEqual(scope['parent_objects_read'], 0)
        self.assertEqual(scope['locked_sample_objects_read'], 0)

    def test_finalization_exports_only_metadata_and_keeps_draft(self):
        _, _, objects, scope = change_scope(self.args)
        original = (self.args.draft / 'dataset_version_draft.json').read_bytes()
        self.args.c_gate2_report = self.args.draft.parent / 'fixture_c_verification.json'
        self.args.training_binding = self.args.draft.parent / 'fixture_training_binding.json'
        self.args.output = self.args.draft.parent / 'finalized'
        self.args.c_acceptance_reference = 'synthetic C acceptance'
        self.args.authorization_reference = 'synthetic release authorization'
        self.write(self.args.c_gate2_report, {
            **scope, 'status': 'remote_increment_pass', 'remote_objects_verified': len(objects),
            'prefix_objects_verified': len(objects), 'prefix_objects_verified_before': len(objects),
            'prefix_objects_verified_after': len(objects), 'errors': [],
        })
        self.write(self.args.training_binding, {
            'status': 'pass', 'locked_sample_objects_read': 0, 'draft_dataset_id': scope['dataset_id'],
            'parent_dataset_id': scope['parent_dataset_id'], 'draft_manifest_sha256': scope['manifest_sha256'],
            'draft_increment_inventory_sha256': scope['inventory_sha256'],
            'parent_manifest_sha256': scope['parent_manifest_sha256'], 'parent_lock_sha256': scope['parent_lock_sha256'],
        })
        finalize(self.args)
        self.assertEqual({p.name for p in self.args.output.iterdir()}, {'dataset_version.json', 'freeze_receipt.json'})
        output = (self.args.output / 'dataset_version.json').read_bytes()
        self.assertEqual(json.loads(output), {**json.loads(original), 'frozen': True})
        receipt = json.loads((self.args.output / 'freeze_receipt.json').read_bytes())
        self.assertEqual(receipt['dataset_version_sha256'], digest(output))
        self.assertEqual(receipt['locked_test_list_sha256'], objects['locked_test_list.json'])
        self.assertEqual((self.args.draft / 'dataset_version_draft.json').read_bytes(), original)
        with self.assertRaisesRegex(ValueError, 'Choose a new private release directory'):
            finalize(self.args)

    def test_rejects_parent_version_tampering_before_schema_checks(self):
        version = json.loads(self.parent_version.read_bytes())
        version['created_by'] = 'changed'
        self.write(self.parent_version, version)
        with self.assertRaisesRegex(ValueError, 'Unexpected bytes: parent_version'):
            change_scope(self.args)

    def test_rejects_digest_bound_parent_schema_invalid_or_unfrozen(self):
        version = json.loads(self.parent_version.read_bytes())
        for change, message in (({'frozen': False}, 'must be frozen'),
                                ({'unexpected': True}, 'violates contract')):
            with self.subTest(change=change):
                self.args.expected_parent_version_sha256 = self.write(self.parent_version, {**version, **change})
                with self.assertRaisesRegex(ValueError, message):
                    change_scope(self.args)

    def test_rejects_modified_lock_members_even_if_new_bytes_are_rebound(self):
        key = 'locked_test_list.json'
        lock = json.loads((self.objects / key).read_bytes())
        lock['rows'][0]['group_id'] = 'another-group'
        self.receipt['objects'][key] = self.write(self.objects / key, lock)
        self.rebind_inventory()
        with self.assertRaisesRegex(ValueError, 'Child locked membership differs'):
            change_scope(self.args)

    def test_rejects_extra_inventory_key_even_if_rebound(self):
        self.receipt['objects']['../outside.json'] = digest(b'outside')
        self.rebind_inventory()
        with self.assertRaisesRegex(ValueError, 'unexpected object keys'):
            change_scope(self.args)

    def test_rejects_duplicate_inventory_key(self):
        raw = self.inventory_path.read_bytes().replace(b'"objects":{', b'"objects":{"manifest.json":"duplicate",')
        self.args.expected_inventory_sha256 = self.write(self.inventory_path, raw)
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            change_scope(self.args)

    def test_rejects_symlink_at_declared_payload_path(self):
        key = 'train-additions/ocr/train.txt'
        file = self.objects / key
        external = self.args.draft.parent / 'outside.txt'
        file.replace(external)
        try:
            file.symlink_to(external)
        except OSError:
            self.skipTest('filesystem does not permit creating links')
        with self.assertRaisesRegex(ValueError, 'Expected a regular file'):
            change_scope(self.args)
