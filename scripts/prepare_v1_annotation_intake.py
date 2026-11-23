"""Convert B's frozen, group-disjoint V1 selection to blank Label Studio tasks."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from check_formal_upload_inventory import sha256_file


ARMS = {'feedback_uncertainty_diversity': 'active', 'random': 'random'}
OFFLINE_POLICY = 'active_first_random_on_remaining_groups'
SHA256 = re.compile(r'[0-9a-f]{64}')
IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def relative_path(value):
    path = PurePosixPath(value)
    require(bool(path.parts) and not path.is_absolute() and '..' not in path.parts
            and '\\' not in value and ':' not in value, 'Expected a relative storage path.')
    return path


def verify_freeze(freeze):
    require(freeze['formal_pool_frozen'] is True and freeze['B_final_source_review_date'],
            'Wait for the signed candidate freeze before preparing annotation tasks.')
    participants = [freeze['A_labeler'], freeze['A_independent_reviewer']]
    require(all(isinstance(person, str) and person.strip() for person in participants)
            and participants[0].strip().casefold() != participants[1].strip().casefold(),
            'Record the annotator and a different independent reviewer.')
    budget = freeze['approved_budget']
    count, seed = budget['active_groups'], budget['seed']
    require(type(count) is int and count > 0 and type(seed) is int and seed >= 0
            and count == budget['control_groups'] and budget['images_per_group'] == 1
            and budget['total_images'] == 2 * count and budget['require_zero_group_overlap'] is True,
            'The frozen budget must be equal across disjoint groups.')
    return count, seed


def verify_selection(selection, metadata, metadata_hash, freeze, count, seed):
    require((selection.get('round_id'), selection.get('status'), selection.get('budget_unit'),
             selection.get('budget_per_arm'), selection.get('seed'), selection.get('arm_disjoint_policy'))
            == ('V1', 'selection_only', 'images', count, seed, OFFLINE_POLICY),
            'Selection metadata disagrees with the frozen V1 budget or method.')
    require((metadata.get('round_id'), metadata.get('split'), metadata.get('status'), metadata.get('feedback_source'))
            == ('V1', 'pool', 'frozen', 'offline') and metadata.get('smoke_only') is False,
            'Expected formal offline V1 features.')
    require(selection.get('source_metadata_sha256') == metadata_hash, 'Selection refers to other feature metadata.')
    for key in ('candidates_sha256', 'dataset_manifest_sha256', 'source_model_sha256', 'blocked_groups_sha256'):
        value = metadata.get(key)
        require(isinstance(value, str) and SHA256.fullmatch(value) and selection.get(key) == value,
                f'Selection and feature metadata disagree on {key}.')
    require(metadata['dataset_manifest_sha256'] == freeze['v0_manifest_sha256'], 'V0 manifest changed.')


def read_candidates(pool_path, blocked, image_root):
    candidates, groups, image_hashes = {}, set(), set()
    for line in pool_path.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        sample, group = row['sample_id'], row['group_id']
        require(row['split'] == 'pool' and sample and group and sample not in candidates
                and group not in groups and group not in blocked, 'Pool contains an invalid or overlapping sample/group.')
        path = (image_root / relative_path(row['image_path'])).resolve()
        require(path.is_relative_to(image_root) and path.suffix.lower() in IMAGE_SUFFIXES,
                f'Invalid image path for {sample}.')
        image_hash = sha256_file(path)
        require(image_hash not in image_hashes, 'Pool contains duplicate image bytes.')
        candidates[sample] = (group, row['image_path'], path, image_hash)
        groups.add(group)
        image_hashes.add(image_hash)
    return candidates


def selected_images(result, count, candidates):
    assignments = {}
    for key, arm in ARMS.items():
        require(len(result[key]) == count, f'Expected {count} selections for each arm.')
        for row in result[key]:
            sample, group = row['sample_id'], row['group_id']
            require(sample in candidates and candidates[sample][0] == group and sample not in assignments,
                    'The arms overlap or reference a sample/group outside the reviewed pool.')
            assignments[sample] = arm
    return assignments


def prepare(args):
    freeze = read_json(args.freeze_record)
    count, seed = verify_freeze(freeze)
    result, metadata = read_json(args.selection), read_json(args.source_metadata)
    verify_selection(result, metadata, sha256_file(args.source_metadata), freeze, count, seed)
    protocol_hash = sha256_file(args.protocol)
    require(protocol_hash == metadata.get('protocol_sha256'), 'Features refer to a different frozen protocol.')
    root = args.dataset_dir.resolve()
    for name, key in {'pool.jsonl': 'pool_input_sha256', 'blocked_groups.json': 'blocked_groups_sha256',
                      'feedback_scores.json': 'feedback_sha256'}.items():
        require(sha256_file(root / name) == freeze['reviewed_inputs'][name] == metadata.get(key),
                f'Frozen inputs differ for {name}.')
    candidates = read_candidates(root / 'pool.jsonl', set(read_json(root / 'blocked_groups.json')), root)
    require(len(candidates) >= 2 * count and len(candidates) == freeze['eligible_groups']
            == result['eligible_images'] == result['eligible_groups'] == metadata['candidate_count'],
            'Eligible sample count changed after freezing.')
    feedback = read_json(root / 'feedback_scores.json')
    require(isinstance(feedback, dict) and feedback.keys() == candidates.keys()
            and all(type(score) in (int, float) and score == 0 for score in feedback.values()),
            'Offline feedback must cover the exact pool and remain zero.')

    audit_path = args.source_audit
    require(sha256_file(audit_path) == freeze['source_and_v0_exclusion_audit_sha256'], 'Source audit differs from the freeze.')
    rows = read_json(audit_path)['records']
    source_images = {row['sample_id']: (row['group_id'], row['image_path'], row['asset_sha256']) for row in rows}
    require(len(rows) == len(source_images)
            and source_images == {sample: (group, relative, digest) for sample, (group, relative, _, digest) in candidates.items()},
            'One or more image bytes or mappings differ from the reviewed candidates.')
    assignments = selected_images(result, count, candidates)
    selection_hash = sha256_file(args.selection)
    order = sorted(assignments, key=lambda sample: hashlib.sha256(f'{selection_hash}:{sample}'.encode()).hexdigest())
    storage = relative_path(args.storage_prefix)
    output = args.output
    require(not output.exists(), 'Choose a new output directory; existing tasks are immutable.')
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.v1-intake-') as temp:
        stage = Path(temp) / 'intake'
        (stage / 'images').mkdir(parents=True)
        tasks, mapping = [], []
        for number, sample in enumerate(order, 1):
            task_id = f'v1-{number:03}'
            group, _, image, digest = candidates[sample]
            target = f'{task_id}{image.suffix.lower()}'
            data = image.read_bytes()
            require(hashlib.sha256(data).hexdigest() == digest, f'Image changed during preparation: {sample}.')
            (stage / 'images' / target).write_bytes(data)
            url = '/data/local-files/?d=' + quote((storage / 'images' / target).as_posix(), safe='/')
            tasks.append({'data': {'trial_id': task_id, 'image': url}})
            mapping.append((task_id, assignments[sample], sample, group, digest))
        write_json(stage / 'tasks.json', tasks)
        assignment_path = stage / 'assignments_private.csv'
        with assignment_path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(('trial_id', 'arm', 'sample_id', 'group_id', 'image_sha256'))
            writer.writerows(mapping)
        write_json(stage / 'intake_receipt.json', {
            'status': 'prepared_pending_real_annotation', 'images_per_arm': count, 'selection_seed': seed,
            'selection_sha256': selection_hash, 'protocol_sha256': protocol_hash,
            'freeze_record_sha256': sha256_file(args.freeze_record),
            'assignments_sha256': sha256_file(assignment_path),
            'task_file_sha256': sha256_file(stage / 'tasks.json'), 'tasks': len(tasks), 'group_overlap': 0,
        })
        stage.rename(output)
    return len(tasks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('selection', 'source-metadata', 'protocol', 'dataset-dir', 'freeze-record', 'source-audit', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--storage-prefix', required=True, help='Relative to the Label Studio local file serving root.')
    args = parser.parse_args()
    try:
        count = prepare(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'V1 intake preparation failed: {exc}\n')
    print(f'Prepared {count} blank Label Studio tasks for human annotation.')


if __name__ == '__main__':
    main()
