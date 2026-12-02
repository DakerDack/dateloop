"""Check A's V1 Active release inputs locally before preparing a formal dataset version."""

import argparse
import json
import re
from collections import Counter
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

if __package__:
    from .refresh_ocr_review import unique_index
    from .stage_dataset_publication import LOCK_FIELDS, digest, schema_validators, validate
    from .verify_published_dataset import CHUNK_SIZE, sha256_chunks
else:
    from refresh_ocr_review import unique_index
    from stage_dataset_publication import LOCK_FIELDS, digest, schema_validators, validate
    from verify_published_dataset import CHUNK_SIZE, sha256_chunks


SHA256 = re.compile(r'[0-9a-f]{64}')
SPLITS = {'train', 'val', 'locked_test'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bare_hash(value):
    suffix = value.removeprefix('sha256:')
    require(SHA256.fullmatch(suffix), 'Expected a SHA-256 digest.')
    return suffix


def read_bound_json(path, expected):
    data = path.read_bytes()
    require(bare_hash(digest(data)) == bare_hash(expected), f'Unexpected bytes: {path.name}')

    def unique_pairs(pairs):
        keys = dict(pairs)
        require(len(keys) == len(pairs), f'Duplicate JSON key: {path.name}')
        return keys

    return json.loads(data, object_pairs_hook=unique_pairs)


def verify_parent(args, validators):
    manifest = read_bound_json(args.parent_manifest, args.expected_parent_manifest_sha256)
    locks = read_bound_json(args.parent_lock_list, args.expected_parent_lock_sha256)
    version = read_bound_json(args.parent_version, args.expected_parent_version_sha256)
    validate(validators['dataset_version'], version, 'Parent DatasetVersion')
    validate(validators['manifest'], manifest, 'Parent manifest')
    require(version['frozen'] is True, 'Parent DatasetVersion must be frozen.')
    parent = version['dataset_id']
    require(parent == manifest['dataset_id'] == locks['dataset_id'], 'Parent dataset IDs do not match.')
    require(bare_hash(version['manifest_sha256']) == bare_hash(args.expected_parent_manifest_sha256),
            'Parent DatasetVersion points to a different manifest.')
    for key in ('parent_dataset_id', 'created_at', 'split_policy_version', 'label_config_version'):
        require(manifest[key] == version[key], f'Parent {key} mismatch.')
    rows = unique_index(manifest['rows'], lambda row: row['sample_id'])
    counts = Counter(row['split'] for row in rows.values())
    require(set(counts) == SPLITS and all(version['counts'][key] == n for key, n in counts.items())
            and version['counts']['total'] == len(rows), 'Parent split counts do not match.')
    require(sum(version['source_composition'].values()) == len(rows), 'Parent source composition does not match its total.')
    groups = {}
    for row in rows.values():
        group, split = row['group_id'], row['split']
        require(group and groups.setdefault(group, split) == split, 'A parent group crosses splits.')
    locked = {r['sample_id']: {key: r[key] for key in LOCK_FIELDS}
              for r in rows.values() if r['split'] == 'locked_test'}
    require(locked == unique_index(locks['rows'], lambda r: r['sample_id']), 'Parent locked test metadata differs.')
    return manifest, version, groups, counts


def checked_members(archive):
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    require(len(names) == len(entries) and all(0 < entry.file_size <= 20 * 1024 * 1024 for entry in entries)
            and sum(entry.file_size for entry in entries) <= 80 * 1024 * 1024, 'Unexpected ZIP members or sizes.')
    for name in names:
        path = PurePosixPath(name)
        require(not path.is_absolute() and '\\' not in name and ':' not in name
                and all(part not in ('', '.', '..') for part in name.split('/')), 'Unsafe ZIP member.')
    sums = {}
    for line in archive.read('SHA256SUMS.txt').decode('ascii').splitlines():
        checksum, name = line.split('  ', 1)
        require(name not in sums and SHA256.fullmatch(checksum), 'Invalid ZIP hash manifest.')
        sums[name] = checksum
    require(sums.keys() == names - {'SHA256SUMS.txt'}, 'ZIP hash manifest has incomplete coverage.')
    for name, checksum in sums.items():
        require(bare_hash(digest(archive.read(name))) == checksum, f'ZIP member hash mismatch: {name}')
    return sums


def verify_arm_manifest(rows):
    groups = {row['group_id'] for row in rows.values()}
    images = {bare_hash(row['image_sha256']) for row in rows.values()}
    require(len(rows) == len(groups) == len(images) == 8 and all(row['split'] == 'train' for row in rows.values()),
            'Expected eight train-only samples in eight independent groups per arm.')
    return groups, images


def check_active_files(archive, sums, active):
    labels = []
    for row in active.values():
        def bound(name, expected, prefix):
            require(name.startswith(prefix) and sums.get(f'active/{name}') == bare_hash(expected),
                    'Active manifest points to a different training file.')
        bound(row['image_path'], row['image_sha256'], 'yolo/images/train/')
        bound(row['yolo_label_path'], row['yolo_label_sha256'], 'yolo/labels/train/')
        bound(row['annotation_path'], row['annotation_sha256'], 'annotations/')
        detection = archive.read(f"active/{row['yolo_label_path']}").splitlines()
        require(len(detection) == len(row['ocr_paths']), 'Active detection and OCR counts differ.')
        for crop in row['ocr_paths']:
            bound(crop['path'], crop['sha256'], 'ocr/images/')
            labels.append(crop['path'].removeprefix('ocr/') + '\t' + crop['text'])
    require(len(labels) == 9 and archive.read('active/ocr/train.txt').decode('utf-8').splitlines() == labels,
            'Expected nine reviewed Active OCR regions matching the training text list.')


@contextmanager
def verified_additions(args, manifest, parent_groups):
    receipt = json.loads(args.additions_receipt.read_bytes())
    with args.additions_zip.open('rb') as stream, ZipFile(stream) as archive:
        stream.seek(0)
        require(bare_hash(sha256_chunks(iter(lambda: stream.read(CHUNK_SIZE), b''))) == bare_hash(receipt['sha256'])
                and stream.tell() == receipt['bytes'], 'A additions ZIP differs from its receipt.')
        sums = checked_members(archive)
        handoff = json.loads(archive.read('handoff_receipt.json'))
        require(sums['handoff_receipt.json'] == bare_hash(receipt['training_handoff_receipt_sha256']),
                'Training handoff receipt mismatch.')
        require(bare_hash(handoff['v0_manifest_sha256']) == bare_hash(args.expected_parent_manifest_sha256),
                'A additions were prepared for a different V0 manifest.')
        qa = json.loads(archive.read('C_review_validation.json'))
        require(sums['C_review_validation.json'] == bare_hash(receipt['review_validation_sha256'])
                and qa['status'] == 'C_PASS_accepted' and qa['accepted_detection_images'] == 16
                and qa['accepted_OCR_regions'] == 18 and qa['rework_rows'] == 0,
                'A additions require completed independent C review.')
        selection = read_bound_json(args.selection, handoff['selection_sha256'])
        require(selection['status'] == 'selection_only' and selection['round_id'] == 'V1' and selection['seed'] == 42
                and selection['budget_per_arm'] == 8 and selection['budget_unit'] == 'images'
                and bare_hash(selection['dataset_manifest_sha256']) == bare_hash(args.expected_parent_manifest_sha256),
                'Expected B formal 8+8 selection for the same parent.')
        arms = {}
        for arm, key in [('active', 'feedback_uncertainty_diversity'), ('random', 'random')]:
            path = f'{arm}/manifest.json'
            require(sums[path] == bare_hash(handoff['arm_manifest_sha256'][arm]), 'An arm manifest was changed.')
            arm_manifest = json.loads(archive.read(path))
            rows = unique_index(arm_manifest['rows'], lambda row: row['sample_id'])
            chosen = unique_index(selection[key], lambda row: row['sample_id'])
            require({k: r['group_id'] for k, r in rows.items()} == {k: r['group_id'] for k, r in chosen.items()},
                    f'{arm} training membership differs from B selection.')
            groups, images = verify_arm_manifest(rows)
            arms[arm] = rows, groups, images
        active, groups, images = arms['active']
        random_rows, random_groups, random_images = arms['random']
        require(not (active.keys() & random_rows.keys() or groups & random_groups or images & random_images),
                'The training arms overlap.')
        require(not (groups & parent_groups.keys() or active.keys() & {row['sample_id'] for row in manifest['rows']}
                     or images & {bare_hash(r['image_sha256']) for r in manifest['rows']}),
                'An Active addition collides with the parent by sample, group or image hash.')
        check_active_files(archive, sums, active)
        yield archive, sums, active, handoff


def preflight(args):
    validators = schema_validators(args.contracts_dir, require_preannotation_source=False)
    manifest, _, parent_groups, counts = verify_parent(args, validators)
    with verified_additions(args, manifest, parent_groups) as (_, sums, _, _):
        active_manifest_sha256 = sums['active/manifest.json']
    return {
        'status': 'A_release_inputs_verified_pending_B_training_lineage_and_C_gate2',
        'parent_dataset_id': manifest['dataset_id'],
        'parent_manifest_sha256': bare_hash(args.expected_parent_manifest_sha256),
        'parent_version_sha256': bare_hash(args.expected_parent_version_sha256),
        'parent_locked_list_sha256': bare_hash(args.expected_parent_lock_sha256),
        'active_additions_manifest_sha256': active_manifest_sha256,
        'parent_counts': dict(counts),
        'proposed_counts': {**counts, 'train': counts['train'] + 8, 'total': sum(counts.values()) + 8},
        'active_new_images': 8,
        'active_new_ocr_regions': 9,
        'random_images_in_proposed_version': 0,
        'locked_sample_objects_read': 0,
        'publication_performed': False,
    }


def add_parent_inputs(parser):
    for flag in ('parent-manifest', 'parent-version', 'parent-lock-list', 'contracts-dir'):
        parser.add_argument(f'--{flag}', type=Path, required=True)
    for flag in ('parent-manifest', 'parent-version', 'parent-lock'):
        parser.add_argument(f'--expected-{flag}-sha256', required=True)


def add_inputs(parser):
    add_parent_inputs(parser)
    for flag in ('additions-zip', 'additions-receipt', 'selection'):
        parser.add_argument(f'--{flag}', type=Path, required=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_inputs(parser)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        report = preflight(args)
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(report, indent=2) + '\n')
    except (BadZipFile, ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'V1 release input check failed: {exc}\n')
    print('V1 Active release inputs verified; formal publication pending B lineage and C Gate 2.')


if __name__ == '__main__':
    main()
