import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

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
                image = root / f'photo-{index}.jpg'
                image.write_bytes(f'fixture image bytes {index}'.encode())
                row = {'sample_id': f'sample-{index}', 'group_id': f'group-{index}', 'image_path': image.name, 'split': 'pool'}
                stream.write(json.dumps(row) + '\n')
                audit.append({**row, 'asset_sha256': sha256_file(image)})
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
            output = self.args.output / 'images' / (row['trial_id'] + '.jpg')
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


if __name__ == '__main__':
    unittest.main()
