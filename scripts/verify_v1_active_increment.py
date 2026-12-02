"""Validate the V1 Active increment locally and optionally read back only its S3 objects."""

import argparse
import json
import os
import re
from pathlib import Path

if __package__:
    from .stage_dataset_publication import LOCK_FIELDS, VERSION_FIELDS, canonical_json, digest, schema_validators, validate
    from .verify_published_dataset import https_endpoint, sha256_file
    from .verify_v1_active_release_inputs import add_parent_inputs, bare_hash, read_bound_json, require, unique_index, verify_parent
    from .v1_increment_remote import verify_remote_increment
    from .v1_increment_training_semantics import verify_training_semantics
else:
    from stage_dataset_publication import LOCK_FIELDS, VERSION_FIELDS, canonical_json, digest, schema_validators, validate
    from verify_published_dataset import https_endpoint, sha256_file
    from verify_v1_active_release_inputs import add_parent_inputs, bare_hash, read_bound_json, require, unique_index, verify_parent
    from v1_increment_remote import verify_remote_increment
    from v1_increment_training_semantics import verify_training_semantics


def added_rows(parent_rows, child_rows):
    parent = unique_index(parent_rows, lambda row: row['sample_id'])
    child = unique_index(child_rows, lambda row: row['sample_id'])
    require(all(child.get(key) == row for key, row in parent.items()), 'An inherited parent row is missing or changed.')
    unique_index(child_rows, lambda row: row['annotation_id'])
    additions = {key: row for key, row in child.items() if key not in parent}
    values = additions.values()
    require(len(values) == 8 and all(row['split'] == 'train' for row in values), 'Expected exactly eight train additions.')
    for field in ('group_id', 'image_sha256'):
        added = {row[field] for row in values}
        require(len(added) == len(values) and not added.intersection(row[field] for row in parent.values()),
                f'Active train additions reuse a parent or another addition {field}.')
    return additions


def keys_for_additions(additions, provenance, prefix):
    lookup = unique_index(provenance, lambda row: row['sample_id'])
    require(lookup.keys() == additions.keys(), 'Private provenance does not cover exactly the new samples.')
    keys = {'manifest.json', 'locked_test_list.json', 'train-additions/ocr/train.txt'}
    crops = 0
    for sample_id, row in additions.items():
        source = lookup[sample_id]
        review_id = source['review_id']
        require(re.fullmatch(r'v1-[0-9]{3,}', review_id), 'Unexpected Active review identifier.')
        image = source['image_path']
        label = source['yolo_label_path']
        annotation = f"annotations/{row['annotation_id']}.json"
        require(re.fullmatch(r'yolo/images/train/' + review_id + r'\.(?:jpg|jpeg|png)', image)
                and label == f'yolo/labels/train/{review_id}.txt'
                and row['group_id'] == source['group_id'] and row['annotation_id'] == source['annotation_id']
                and row['image_uri'] == f'{prefix}/train-additions/{image}'
                and row['annotation_uri'] == f'{prefix}/{annotation}', 'Active row does not match its child object paths.')
        keys.update((annotation, f'train-additions/{image}', f'train-additions/{label}'))
        for crop in source['ocr_crops']:
            require(re.fullmatch(r'ocr/images/' + review_id + r'_[0-9a-f]{24}\.png', crop['path']),
                    'Unexpected Active OCR object path.')
            keys.add('train-additions/' + crop['path'])
            crops += 1
    require(crops == 9 and len(keys) == 36, 'Expected 36 unique increment objects including nine OCR crops.')
    return keys


def payload_path(root, name):
    file = root / name
    require(file.is_file() and not file.is_symlink() and file.resolve() == root.resolve() / name,
            'Expected a regular file at its declared increment path.')
    return file


def change_scope(args):
    draft = args.draft
    objects_dir = draft / 'objects'
    require(not objects_dir.is_symlink() and objects_dir.parent.resolve() == objects_dir.resolve().parent,
            'Expected the draft objects directory.')
    receipt = read_bound_json(draft / 'increment_inventory_draft.json', args.expected_inventory_sha256)
    require(receipt['schema_version'] == 'dateloop-v1-active-draft-v1' and receipt['status'] == 'private_draft'
            and receipt['frozen'] is False and receipt['uploaded'] is False, 'Expected a private Active draft inventory.')
    draft_version_bytes = (draft / 'dataset_version_draft.json').read_bytes()
    candidate = json.loads(draft_version_bytes)
    validators = schema_validators(args.contracts_dir, require_preannotation_source=False)
    parent, parent_version, _, counts = verify_parent(args, validators)
    validate(validators['dataset_version'], candidate, 'V1 Active DatasetVersion draft')
    require(candidate['frozen'] is False and candidate['parent_dataset_id'] == receipt['parent_dataset_id'] == parent['dataset_id']
            and candidate['dataset_id'] == receipt['dataset_id'] != parent['dataset_id'], 'Unexpected draft lineage or state.')
    require(bare_hash(receipt['parent_manifest_sha256']) == bare_hash(args.expected_parent_manifest_sha256)
            and bare_hash(receipt['parent_lock_sha256']) == bare_hash(args.expected_parent_lock_sha256),
            'Draft inventory points to different parent hashes.')
    parent_version_sha256 = 'sha256:' + bare_hash(args.expected_parent_version_sha256)
    if 'parent_version_sha256' in receipt:
        require(bare_hash(receipt['parent_version_sha256']) == bare_hash(parent_version_sha256),
                'Draft inventory points to a different parent DatasetVersion.')

    base, separator, name = parent_version['manifest_uri'].rpartition('/')
    ancestor, _, dataset_dir = base.rpartition('/')
    prefix = f"{ancestor}/{candidate['dataset_id']}"
    match = re.fullmatch(r's3://([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9_./-]+)', prefix)
    require(separator and name == 'manifest.json' and dataset_dir == parent['dataset_id']
            and match and all(part not in ('', '.', '..') for part in match[2].split('/'))
            and receipt['s3_prefix'] == prefix and candidate['manifest_uri'] == f'{prefix}/manifest.json',
            'The increment must use the new child prefix beside its accepted parent.')

    inventory = receipt['objects']
    manifest = read_bound_json(payload_path(objects_dir, 'manifest.json'), inventory['manifest.json'])
    validate(validators['manifest'], manifest, 'V1 Active manifest')
    require(candidate['manifest_sha256'] == inventory['manifest.json']
            and all(candidate[key] == manifest[key] for key in VERSION_FIELDS)
            and all(manifest[key] == parent[key] for key in ('split_policy_version', 'label_config_version')),
            'Manifest identity, digest or inherited policies differ.')
    additions = added_rows(parent['rows'], manifest['rows'])
    expected_counts = {**counts, 'train': counts['train'] + len(additions), 'total': len(manifest['rows']), 'candidate_pool': 0}
    composition = parent_version['source_composition'].copy()
    composition['public_dataset'] += len(additions)
    require(candidate['counts'] == receipt['proposed_counts'] == expected_counts
            and candidate['source_composition'] == composition, 'The proposed split counts or source composition differ.')
    locked = read_bound_json(payload_path(objects_dir, 'locked_test_list.json'), inventory['locked_test_list.json'])
    locked_rows = [{key: row[key] for key in LOCK_FIELDS} for row in manifest['rows'] if row['split'] == 'locked_test']
    parent_locked = read_bound_json(args.parent_lock_list, args.expected_parent_lock_sha256)
    require(locked == {'dataset_id': candidate['dataset_id'], 'rows': locked_rows}
            and locked_rows == parent_locked['rows'], 'Child locked membership differs from the accepted parent.')

    provenance = json.loads((draft / 'private_provenance.json').read_bytes())
    keys = keys_for_additions(additions, provenance, prefix)
    require(inventory.keys() == keys, 'Increment inventory contains missing or unexpected object keys.')
    local_keys = {p.relative_to(objects_dir).as_posix() for p in objects_dir.rglob('*') if p.is_file()}
    require(local_keys == keys, 'On-disk objects differ from the increment inventory.')
    for key in sorted(keys):
        file = payload_path(objects_dir, key)
        require(sha256_file(file) == inventory[key], f'Local increment hash mismatch: {key}')
    for row in additions.values():
        image_key = row['image_uri'].removeprefix(prefix + '/')
        annotation_key = row['annotation_uri'].removeprefix(prefix + '/')
        annotation = json.loads(payload_path(objects_dir, annotation_key).read_bytes())
        validate(validators['annotation'], annotation, 'Active annotation')
        core = {key: annotation[key] for key in ('sample_id', 'boxes', 'ocr', 'label_config_version')}
        require(annotation['sample_id'] == row['sample_id'] and annotation['annotation_id'] == row['annotation_id']
                and annotation['label_config_version'] == candidate['label_config_version']
                and annotation['origin'] == 'manual' and annotation['review_status'] == 'accepted'
                and digest(canonical_json(core)) == row['annotation_sha256'] == annotation['annotation_sha256']
                and inventory[image_key] == row['image_sha256'], 'Active file or annotation core does not match its manifest row.')
    verify_training_semantics(objects_dir, additions, provenance, prefix)

    return match[1], match[2], inventory, {
        'scope': 'v1_active_increment_only',
        'dataset_id': candidate['dataset_id'], 'parent_dataset_id': parent['dataset_id'],
        'manifest_sha256': candidate['manifest_sha256'], 'parent_manifest_sha256': receipt['parent_manifest_sha256'],
        'dataset_version_draft_sha256': digest(draft_version_bytes),
        'parent_version_sha256': parent_version_sha256,
        'parent_lock_sha256': receipt['parent_lock_sha256'], 'inventory_sha256': 'sha256:' + bare_hash(args.expected_inventory_sha256),
        'parent_rows_preserved': len(parent['rows']), 'increment_objects_verified_local': len(inventory),
        'parent_objects_read': 0, 'locked_sample_objects_read': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_parent_inputs(parser)
    for option in ('draft', 'report'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    parser.add_argument('--expected-inventory-sha256', required=True)
    parser.add_argument('--check-remote', action='store_true', help='GET and hash the 36 child objects after publication.')
    parser.add_argument('--endpoint', default=os.environ.get('MINIO_ENDPOINT'), help='HTTPS endpoint used only with --check-remote.')
    args = parser.parse_args()
    try:
        require(not args.report.exists(), 'Choose a new verification report path.')
        bucket, prefix, objects, report = change_scope(args)
        report.update(status='local_increment_pass', remote_objects_verified=0)
        if args.check_remote:
            from minio import Minio
            endpoint = https_endpoint(args.endpoint, os.environ.get('MINIO_SECURE'))
            client = Minio(endpoint, access_key=os.environ.get('MINIO_ACCESS_KEY'),
                           secret_key=os.environ.get('MINIO_SECRET_KEY'), secure=True, region='us-east-1')
            report.update(verify_remote_increment(client, bucket, prefix, objects))
        with args.report.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(report, indent=2) + '\n')
    except (ImportError, OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f'V1 Active increment check failed: {exc}\n')
    print(report['status'])
    return int(report['status'] == 'remote_increment_failed')


if __name__ == '__main__':
    raise SystemExit(main())
