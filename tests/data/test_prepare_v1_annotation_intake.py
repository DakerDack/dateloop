import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

from package_v1_reviewed_annotations import EFFORT_FIELDS, OCR_REVIEW_FIELDS, TIME_FIELDS, run, write_csv
from check_review_readiness import DETECTION_FIELDS
from prepare_v1_annotation_intake import OFFLINE_POLICY, prepare, sha256_file, write_json


class V1AnnotationIntakeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        pool = root / 'pool.jsonl'
        pool.write_text('', encoding='utf-8')
        audit = []
        with pool.open('a', encoding='utf-8') as stream:
            for index in range(3):
                suffix = '.png' if index == 1 else '.jpg'
                image = root / f'photo-{index}{suffix}'
                Image.new('RGB', (100, 60), (60 * index, 20, 45)).save(image)
                row = {'sample_id': f'sample-{index}', 'group_id': f'group-{index}', 'image_path': image.name, 'split': 'pool'}
                stream.write(json.dumps(row) + '\n')
                audit.append({**row, 'asset_sha256': sha256_file(image), 'title': image.name,
                              'author': 'Synthetic Fixture', 'license': 'CC0', 'license_url': 'https://example.com/license',
                              'source_url': 'https://example.com/image', 'preview_url': 'https://example.com/preview',
                              'preview_width': 100, 'preview_height': 60})
        write_json(root / 'blocked_groups.json', ['excluded'])
        write_json(root / 'feedback_scores.json', {row['sample_id']: 0 for row in audit})
        self.args = SimpleNamespace(dataset_dir=root, freeze_record=root / 'freeze.json', selection=root / 'selection.json',
                                    source_metadata=root / 'features.json', source_audit=root / 'audit.json',
                                    protocol=root / 'protocol.yaml', output=root / 'output', storage_prefix='v1_trial')
        self.args.protocol.write_text('status: frozen\n', encoding='utf-8')
        write_json(self.args.source_audit, {'records': audit})
        hashes = {name: sha256_file(root / name) for name in ('pool.jsonl', 'blocked_groups.json', 'feedback_scores.json')}
        self.freeze = {'formal_pool_frozen': True, 'B_final_source_review_date': '2026-11-23',
                       'A_labeler': 'reviewer-one', 'A_independent_reviewer': 'reviewer-two', 'eligible_groups': 3,
                       'approved_budget': {'active_groups': 1, 'control_groups': 1, 'images_per_group': 1,
                                           'total_images': 2, 'seed': 42, 'require_zero_group_overlap': True},
                       'v0_manifest_sha256': 'a' * 64, 'reviewed_inputs': hashes,
                       'source_and_v0_exclusion_audit_sha256': sha256_file(self.args.source_audit)}
        write_json(self.args.freeze_record, self.freeze)
        self.metadata = {'round_id': 'V1', 'split': 'pool', 'status': 'frozen', 'smoke_only': False, 'feedback_source': 'offline',
                         'candidate_count': 3, 'candidates_sha256': 'b' * 64, 'source_model_sha256': 'c' * 64,
                         'dataset_manifest_sha256': self.freeze['v0_manifest_sha256'], 'pool_input_sha256': hashes['pool.jsonl'],
                         'blocked_groups_sha256': hashes['blocked_groups.json'], 'feedback_sha256': hashes['feedback_scores.json'],
                         'protocol_sha256': sha256_file(self.args.protocol)}
        write_json(self.args.source_metadata, self.metadata)
        self.result = {key: self.metadata[key] for key in ('candidates_sha256', 'dataset_manifest_sha256',
                                                           'source_model_sha256', 'blocked_groups_sha256')}
        self.result.update(round_id='V1', status='selection_only', budget_unit='images', budget_per_arm=1, seed=42,
                           arm_disjoint_policy=OFFLINE_POLICY, source_metadata_sha256=sha256_file(self.args.source_metadata),
                           eligible_images=3, eligible_groups=3,
                           feedback_uncertainty_diversity=[{'sample_id': 'sample-0', 'group_id': 'group-0'}],
                           random=[{'sample_id': 'sample-1', 'group_id': 'group-1'}])
        write_json(self.args.selection, self.result)

    def test_prepare_blank_tasks_with_private_arm_mapping(self):
        self.assertEqual(prepare(self.args), 2)
        tasks = json.loads((self.args.output / 'tasks.json').read_bytes())
        self.assertEqual(set(tasks[0]), {'data'})
        self.assertTrue(all(set(task['data']) == {'trial_id', 'image'} for task in tasks))
        self.assertTrue(all(task['data']['image'].startswith('/data/local-files/?d=v1_trial/images/v1-') for task in tasks))
        with (self.args.output / 'assignments_private.csv').open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual({row['arm'] for row in rows}, {'active', 'random'})
        self.assertEqual({row['group_id'] for row in rows}, {'group-0', 'group-1'})
        for row in rows:
            output = next((self.args.output / 'images').glob(row['trial_id'] + '.*'))
            self.assertEqual(sha256_file(output), row['image_sha256'])

    def test_unfrozen_or_same_reviewer_is_rejected(self):
        self.freeze['formal_pool_frozen'] = False
        write_json(self.args.freeze_record, self.freeze)
        with self.assertRaisesRegex(ValueError, 'signed candidate freeze'):
            prepare(self.args)
        self.freeze['formal_pool_frozen'] = True
        self.freeze['A_independent_reviewer'] = ' Reviewer-One '
        write_json(self.args.freeze_record, self.freeze)
        with self.assertRaisesRegex(ValueError, 'independent reviewer'):
            prepare(self.args)
        self.assertFalse(self.args.output.exists())

    def test_selection_cannot_overlap_groups(self):
        self.result['random'] = self.result['feedback_uncertainty_diversity']
        write_json(self.args.selection, self.result)
        with self.assertRaisesRegex(ValueError, 'arms overlap'):
            prepare(self.args)
        self.assertFalse(self.args.output.exists())

    def test_smoke_metadata_cannot_open_real_tasks(self):
        self.metadata['smoke_only'] = True
        write_json(self.args.source_metadata, self.metadata)
        self.result['source_metadata_sha256'] = sha256_file(self.args.source_metadata)
        write_json(self.args.selection, self.result)
        with self.assertRaisesRegex(ValueError, 'formal offline V1 features'):
            prepare(self.args)
        self.assertFalse(self.args.output.exists())

    def test_image_replacement_after_review_is_rejected(self):
        (self.args.dataset_dir / 'photo-0.jpg').write_bytes(b'replacement')
        with self.assertRaisesRegex(ValueError, 'image bytes or mappings'):
            prepare(self.args)
        self.assertFalse(self.args.output.exists())

    def review_fixture(self):
        prepare(self.args)
        tasks = json.loads((self.args.output / 'tasks.json').read_bytes())
        for index, task in enumerate(tasks, 1):
            task['id'] = index
            task['annotations'] = [{'id': index + 100, 'completed_by': {'id': 42}, 'was_cancelled': False,
                                    'created_at': '2026-11-23T08:00:00Z', 'result': [
                                        {'id': 'r1', 'type': 'rectanglelabels', 'original_width': 100, 'original_height': 60,
                                         'value': {'x': 10, 'y': 20, 'width': 30, 'height': 25, 'rectanglelabels': ['date_region']}}
                                    ]}]
        root = self.args.dataset_dir
        export = root / 'export.json'
        write_json(export, tasks)
        review = root / 'review'
        options = SimpleNamespace(mode='prepare-review', intake=self.args.output, freeze_record=self.args.freeze_record,
                                  label_studio_export=export, output=review, labeler_id=42)
        self.assertEqual(run(options), {'images': 2, 'crops': 2})
        options.mode, options.output, options.review_dir = 'package', root / 'handoff', review
        options.source_audit = self.args.source_audit
        options.first_label_studio_export = root / 'first_export.json'
        write_json(options.first_label_studio_export, tasks)
        return options, tasks

    def approve_fixture(self, review):
        approval = {'review_status': 'accepted', 'reviewer': 'reviewer-two', 'reviewed_at': '2026-11-23T08:10:00Z'}
        for name, fields, updates in (
            ('box_review.csv', DETECTION_FIELDS, approval),
            ('ocr_review.csv', OCR_REVIEW_FIELDS, {**approval, 'confirmed_transcription': '2026.11.23'}),
            ('effort.csv', EFFORT_FIELDS, {**dict.fromkeys(TIME_FIELDS, 4), 'timing_source': 'Fixture'}),
        ):
            path = review / name
            with path.open(encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            write_csv(path, fields, ({**row, **updates} for row in rows))

    def test_review_and_package_keep_both_arms_and_original_images(self):
        opts, _ = self.review_fixture()
        self.approve_fixture(opts.review_dir)
        self.assertEqual(run(opts), dict.fromkeys(('active', 'random'), {'images': 1, 'groups': 1, 'regions': 1}))
        for arm, suffix, sample in (('active', '.jpg', 'sample-0'), ('random', '.png', 'sample-1')):
            root = opts.output / arm
            manifest = json.loads((root / 'manifest.json').read_bytes())
            self.assertEqual(manifest['effort_totals']['qa_sec'], {'valid': 1, 'sum': 4, 'median': 4})
            row = manifest['rows'][0]
            self.assertEqual(row['sample_id'], sample)
            self.assertEqual(Path(row['image_path']).suffix, suffix)
            self.assertEqual(sha256_file(root / row['image_path']), row['image_sha256'])
            crop, text = (root / 'ocr/train.txt').read_text(encoding='utf-8').strip().split('\t')
            self.assertEqual(text, '2026.11.23')
            self.assertTrue((root / 'ocr' / crop).is_file())
            self.assertTrue((root / row['yolo_label_path']).read_text().startswith('0 '))
            self.assertFalse((root / 'yolo/images/locked_test').exists())

    def test_editing_a_reviewed_box_cannot_reuse_approval(self):
        opts, tasks = self.review_fixture()
        self.approve_fixture(opts.review_dir)
        tasks[0]['annotations'][0]['result'][0]['value']['width'] += 1
        write_json(opts.label_studio_export, tasks)
        with self.assertRaisesRegex(ValueError, 'Detection changed after review'):
            run(opts)
        self.assertFalse(opts.output.exists())

    def test_rotated_annotation_runs_through_blind_handoff_and_training_pack(self):
        opts, tasks = self.review_fixture()
        target = tasks[0]
        result = target['annotations'][0]['result'][0]
        result['value'].update(x=30, y=20, width=30, height=25, rotation=90)
        write_json(opts.label_studio_export, tasks)
        original = opts.label_studio_export.read_bytes()
        opts.mode, opts.output = 'prepare-review', self.args.dataset_dir / 'rotated-review'
        self.assertEqual(run(opts), {'images': 2, 'crops': 2})
        opts.review_dir = opts.output
        opts.first_label_studio_export.write_bytes(original)
        opts.mode, opts.output = 'review-handoff', self.args.dataset_dir / 'rotated-handoff'
        with ZipFile(opts.output / run(opts)['bundle']) as bundle:
            exported = json.loads(bundle.read('review_annotations.json'))
            observed = next(x['annotations'][0]['result'][0] for x in exported if x['id'] == target['id'])
            self.assertEqual(observed['value']['rotation'], 90)
        self.approve_fixture(opts.review_dir)
        opts.mode, opts.output = 'package', self.args.dataset_dir / 'rotated-packages'
        run(opts)
        rid = target['data']['trial_id']
        label = next(opts.output.glob(f'*/yolo/labels/train/{rid}.txt'))
        coords = label.read_text(encoding='utf-8').split()
        self.assertEqual(coords[0], '0')
        self.assertEqual(tuple(map(float, coords[1:])), (0.225, 0.45, 0.15, 0.5))
        crop = next(opts.output.glob(f'*/ocr/images/{rid}_*.png'))
        with Image.open(crop) as rectified:
            self.assertEqual(rectified.size, (30, 15))
        self.assertEqual(opts.label_studio_export.read_bytes(), original)

    def test_blind_handoff_contains_exact_current_material_without_arm_mapping(self):
        opts, tasks = self.review_fixture()
        opts.mode = 'review-handoff'
        for task in tasks:
            task['data']['selection_arm'] = 'hidden-arm'
            task['annotations'][0]['completed_by']['email'] = 'private@example.com'
        write_json(opts.label_studio_export, tasks)
        summary = run(opts)
        artifact = opts.output / summary['bundle']
        self.assertEqual(sha256_file(artifact), summary['sha256'])
        with ZipFile(artifact) as bundle:
            files = set(bundle.namelist())
            receipt = json.loads(bundle.read('review_handoff_receipt.json'))
            self.assertEqual(files - {'review_handoff_receipt.json'}, set(receipt['files_sha256']))
            self.assertEqual(files - {name for name in files if name.startswith(('images/', 'ocr_crops/'))}, {
                'tasks.json', 'first_annotations.json', 'review_annotations.json', 'intake_receipt.json', 'review_handoff_receipt.json',
                'box_review.csv', 'ocr_review.csv', 'effort.csv'})
            results = json.loads(bundle.read('review_annotations.json'))
            for task in results:
                self.assertEqual(set(task['data']), {'trial_id', 'image'})
                self.assertIn(task['data']['image'], files)
                self.assertEqual(task['annotations'][0]['completed_by'], 42)
                self.assertEqual(task['annotations'][0]['result'], tasks[task['id'] - 1]['annotations'][0]['result'])
            first = json.loads(bundle.read('first_annotations.json'))
            self.assertEqual(first, results)
            self.assertEqual(receipt['first_export_sha256'], sha256_file(opts.first_label_studio_export))
            self.assertEqual(receipt['current_export_sha256'], sha256_file(opts.label_studio_export))
            self.assertEqual(summary['images'], 2)
            self.assertEqual(summary['crops'], 2)

    def test_blind_handoff_rejects_changed_crop(self):
        opts, _ = self.review_fixture()
        opts.mode = 'review-handoff'
        crop = next((opts.review_dir / 'ocr_crops').glob('*.png'))
        crop.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'OCR crop bytes changed'):
            run(opts)
        self.assertFalse(opts.output.exists())

    def test_blind_handoff_keeps_distinct_first_and_reworked_boxes(self):
        opts, tasks = self.review_fixture()
        edited = tasks[0]['annotations'][0]
        edited['result'][0]['value']['width'] = 48
        edited['updated_at'] = '2026-11-23T08:22:00Z'
        write_json(opts.label_studio_export, tasks)
        opts.mode = 'prepare-review'
        opts.review_dir = self.args.dataset_dir / 'review-v2'
        opts.output = opts.review_dir
        run(opts)
        opts.mode = 'review-handoff'
        opts.output = self.args.dataset_dir / 'reviewer-handoff-v2'
        summary = run(opts)
        with ZipFile(opts.output / summary['bundle']) as bundle:
            first = json.loads(bundle.read('first_annotations.json'))
            current = json.loads(bundle.read('review_annotations.json'))
            original = next(task['annotations'][0] for task in first if task['id'] == tasks[0]['id'])
            reworked = next(task['annotations'][0] for task in current if task['id'] == tasks[0]['id'])
            self.assertEqual(original['id'], reworked['id'])
            self.assertEqual(original['result'][0]['value']['width'], 30)
            self.assertEqual(reworked['result'][0]['value']['width'], 48)
            self.assertEqual(reworked['updated_at'], edited['updated_at'])
            receipt = json.loads(bundle.read('review_handoff_receipt.json'))
            self.assertNotEqual(receipt['first_export_sha256'], receipt['current_export_sha256'])

    def test_blind_handoff_rejects_export_marked_first_after_current_annotation(self):
        opts, tasks = self.review_fixture()
        opts.mode = 'review-handoff'
        tasks[0]['annotations'][0]['created_at'] = '2026-11-24T08:00:00Z'
        write_json(opts.first_label_studio_export, tasks)
        with self.assertRaisesRegex(ValueError, 'First annotation does not match task or precede'):
            run(opts)
        self.assertFalse(opts.output.exists())


if __name__ == '__main__':
    unittest.main()
