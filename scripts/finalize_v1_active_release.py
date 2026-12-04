"""Generate two private V1 release metadata files after authorization and Gate 2."""

import argparse
import json
import tempfile
from pathlib import Path

if __package__:
    from .stage_dataset_publication import canonical_json, digest, schema_validators, validate
    from .verify_v1_active_increment import change_scope
    from .verify_v1_active_release_inputs import add_parent_inputs, bare_hash, read_bound_json, require
else:
    from stage_dataset_publication import canonical_json, digest, schema_validators, validate
    from verify_v1_active_increment import change_scope
    from verify_v1_active_release_inputs import add_parent_inputs, bare_hash, read_bound_json, require


def check_accepted_evidence(scope, objects, gate2, training):
    require(gate2['status'] == 'remote_increment_pass' and gate2['remote_objects_verified'] == len(objects)
            and gate2['locked_sample_objects_read'] == gate2['parent_objects_read'] == 0
            and gate2.get('errors') == [], 'C Gate 2 did not accept the full increment within scope.')
    for key in ('scope', 'dataset_id', 'parent_dataset_id', 'parent_rows_preserved'):
        require(gate2[key] == scope[key], f'C Gate 2 differs in {key}.')
    for key in ('manifest_sha256', 'parent_manifest_sha256', 'parent_lock_sha256', 'inventory_sha256',
                'parent_version_sha256', 'dataset_version_draft_sha256'):
        require(key in gate2, f'C Gate 2 is missing {key}.')
        require(bare_hash(gate2[key]) == bare_hash(scope[key]), f'C Gate 2 differs in {key}.')
    for key in ('prefix_objects_verified', 'prefix_objects_verified_before', 'prefix_objects_verified_after'):
        require(key in gate2, f'C Gate 2 is missing {key}.')
        require(gate2[key] == len(objects), f'C Gate 2 prefix membership is incomplete: {key}.')

    require(training['status'] == 'pass' and training['locked_sample_objects_read'] == 0
            and training['draft_dataset_id'] == scope['dataset_id']
            and training['parent_dataset_id'] == scope['parent_dataset_id'], 'B training linkage does not match this increment.')
    for recorded_key, scope_key in (('draft_manifest_sha256', 'manifest_sha256'),
                                    ('draft_increment_inventory_sha256', 'inventory_sha256'),
                                    ('parent_manifest_sha256', 'parent_manifest_sha256'),
                                    ('parent_lock_sha256', 'parent_lock_sha256')):
        require(bare_hash(training[recorded_key]) == bare_hash(scope[scope_key]), f'B training linkage differs in {recorded_key}.')


def finalize(args):
    require(not args.output.exists(), 'Choose a new private release directory.')
    require(args.authorization_reference.strip() and args.c_acceptance_reference.strip(),
            'Supply the references for actual release authorization and C acceptance.')
    _, _, objects, scope = change_scope(args)
    gate2_bytes = args.c_gate2_report.read_bytes()
    training_bytes = args.training_binding.read_bytes()
    check_accepted_evidence(scope, objects, json.loads(gate2_bytes), json.loads(training_bytes))
    version = read_bound_json(args.draft / 'dataset_version_draft.json', scope['dataset_version_draft_sha256'])
    version['frozen'] = True
    validators = schema_validators(args.contracts_dir, require_preannotation_source=False)
    validate(validators['dataset_version'], version, 'Frozen V1 Active DatasetVersion')
    version_bytes = canonical_json(version)
    receipt = {
        'schema_version': 'dateloop-v1-active-freeze-v1',
        'dataset_id': version['dataset_id'],
        'parent_dataset_id': version['parent_dataset_id'],
        'manifest_sha256': scope['manifest_sha256'],
        'dataset_version_sha256': digest(version_bytes),
        'locked_test_list_sha256': objects['locked_test_list.json'],
        'parent_manifest_sha256': scope['parent_manifest_sha256'],
        'parent_version_sha256': scope['parent_version_sha256'],
        'parent_lock_sha256': scope['parent_lock_sha256'],
        'inventory_sha256': scope['inventory_sha256'],
        'c_gate2_report_sha256': digest(gate2_bytes),
        'training_binding_sha256': digest(training_bytes),
        'c_acceptance_reference': args.c_acceptance_reference,
        'authorization_reference': args.authorization_reference,
        'frozen': True,
    }
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix='.active-freeze-') as temp:
        bundle = Path(temp) / 'metadata'
        bundle.mkdir()
        (bundle / 'dataset_version.json').write_bytes(version_bytes)
        (bundle / 'freeze_receipt.json').write_bytes(canonical_json(receipt))
        bundle.rename(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_parent_inputs(parser)
    for option in ('draft', 'c-gate2-report', 'training-binding', 'output'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    parser.add_argument('--expected-inventory-sha256', required=True)
    parser.add_argument('--c-acceptance-reference', required=True, help='Reference to C’s actual acceptance, including prefix membership.')
    parser.add_argument('--authorization-reference', required=True, help='Reference to the actual authorization for final release.')
    try:
        finalize(parser.parse_args())
    except (ImportError, OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f'V1 Active freeze preparation failed: {exc}\n')
    print('Private V1 Active release metadata generated.')


if __name__ == '__main__':
    main()
