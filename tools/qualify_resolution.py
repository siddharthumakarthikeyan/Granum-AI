"""Validation-selected resolution intervention, with unchanged pretrained weights.

Preserves prior experiments. Saves the decision before test inference. The historical
COCO test has already been examined, so this is exploratory evidence, not a fresh
customer-domain holdout or evidence of improved training/data selection.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from qualify_coco_people import digest, write_json
from run_coco_people import collect


def select_resolution(results: dict[int, dict], minimum_gain: float = 0.005) -> int:
    """Prefer the smaller setting on ties; require half an AP point to change."""
    best = max(results, key=lambda size: (results[size]['official_coco']['AP'], -size))
    gain = results[best]['official_coco']['AP'] - results[640]['official_coco']['AP']
    return best if gain >= minimum_gain else 640


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('data/qualification/coco-person'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--weights', type=Path, default=Path('yolo11n.pt'))
    parser.add_argument('--device', default='cuda:0')
    args = parser.parse_args()
    root, output, weights = args.data.resolve(), args.output.resolve(), args.weights.resolve()
    if output.exists():
        raise RuntimeError('Use a new output directory; previous evidence must be preserved')

    import torch
    import ultralytics
    from ultralytics import YOLO

    import granum
    from granum.formats.coco import table_from_coco
    from granum.licensing import Licensing, set_licensing

    if not torch.cuda.is_available():
        raise RuntimeError('CUDA required for this controlled run')
    torch.set_num_threads(4)
    torch.cuda.set_device(args.device)
    manifest = json.loads((root / 'manifest.json').read_text())
    identities: dict[str, set[str]] = {}
    for split in ('train', 'valid', 'test'):
        entries = [e for e in manifest['images'] if e['split'] == split]
        identities[split] = {e['sha256'] for e in entries}
        for entry in entries:
            if digest(root / entry['path']) != entry['sha256']:
                raise RuntimeError(f"Source image changed: {entry['path']}")
    if any(identities[a] & identities[b] for a, b in [('train', 'valid'), ('train', 'test'), ('valid', 'test')]):
        raise RuntimeError('Duplicate image bytes across splits')
    fingerprints = {split: digest(root / f'{split}.json') for split in ('train', 'valid', 'test')}
    output.mkdir(parents=True)
    protocol = {
        'hypothesis': 'More input detail may improve small-person detection without replacing the pretrained head.',
        'intervention': 'Inference resolution only; no training, label changes or model selection.',
        'candidates': [640, 960, 1280], 'baseline': 640,
        'selection': 'Maximum validation bbox AP; smaller resolution wins exact ties; change requires >=0.5 AP points.',
        'primary_metric': 'Official COCO bbox AP at IoU .50:.05:.95, reported in 0-100 points.',
        'secondary_metrics': ['AP_small', 'AP_medium', 'AP_large', 'AP50', 'predict_seconds', 'peak_cuda_bytes'],
        'weights_sha256': digest(weights), 'manifest_sha256': digest(root / 'manifest.json'),
        'annotations_sha256': fingerprints, 'runner_sha256': digest(Path(__file__)),
        'torch': str(torch.__version__), 'ultralytics': ultralytics.__version__,
        'gpu': torch.cuda.get_device_name(),
        'limitations': [
            'COCO pretrained model; validation data overlaps its pretraining dataset.',
            'The historical test was examined in previous experiments and failure discovery; this is not a fresh holdout.',
            'No customer-domain, training or data-curation improvement claim.',
            'Single deterministic inference run; no confidence interval or repeated timing measurement.',
            'Shared laptop timings are descriptive; higher resolution has a different compute budget.',
        ],
    }
    write_json(output / 'protocol.json', protocol)
    set_licensing(Licensing.open())
    granum.set_config(granum.Config.load(overrides={'project-root-url': str(output / 'workspace')}, use_config_files=False, use_env=False))
    model = YOLO(str(weights))
    if model.names.get(0) != 'person' or len(model.names) != 80:
        raise RuntimeError('Expected unchanged 80-class COCO detector with person class 0')

    def evaluate(split: str, size: int) -> dict:
        copied = output / f'{split}.json'
        if not copied.exists():
            shutil.copyfile(root / f'{split}.json', copied)
        table = table_from_coco(copied, root / 'images' / ('val2017' if split == 'test' else 'train2017'),
                                project_name='resolution-intervention', dataset_name='people', table_name=f'{split}-{size}')
        run = granum.init('resolution-intervention', f'{split}-{size}', parameters={
            'intervention': 'input-resolution', 'imgsz': size, 'weights_sha256': protocol['weights_sha256'],
            'protocol': str(output / 'protocol.json'), 'split': split,
        })
        result, _ = collect(model, table, run, split, args.device, size=size, official=copied, manifest=manifest)
        run.set_status('finished')
        result['run_url'] = str(run.url)
        write_json(output / f'{split}-{size}.json', result)
        print(f"{split} {size}: AP={result['official_coco']['AP'] * 100:.3f}; small AP={result['official_coco']['AP_small'] * 100:.3f}", flush=True)
        return result

    validation = {size: evaluate('valid', size) for size in protocol['candidates']}
    chosen = select_resolution(validation)
    write_json(output / 'frozen-decision.json', {
        'selected_resolution': chosen, 'validation': validation,
        'protocol_sha256': digest(output / 'protocol.json'),
        'test_predictions_started': False,
    })
    print(f'Frozen validation selection: {chosen}', flush=True)
    baseline = evaluate('test', 640)
    candidate = baseline if chosen == 640 else evaluate('test', chosen)
    delta = {key: 100 * (value - baseline['official_coco'][key])
             for key, value in candidate['official_coco'].items()
             if value is not None and baseline['official_coco'][key] is not None}
    report = {
        'protocol': protocol, 'selected_resolution': chosen,
        'decision_sha256': digest(output / 'frozen-decision.json'),
        'validation': validation, 'test_baseline': baseline, 'test_candidate': candidate,
        'test_delta_points': delta,
        'inference_time_ratio': candidate['predict_seconds'] / baseline['predict_seconds'],
        'observed_improvement': delta['AP'] > 0,
        'interpretation': 'Exploratory inference-setting comparison; confirm on a fresh customer holdout before a pilot accuracy claim.',
    }
    if any(digest(root / f'{split}.json') != fingerprint for split, fingerprint in fingerprints.items()):
        raise RuntimeError('Source annotations changed during experiment')
    if digest(weights) != protocol['weights_sha256']:
        raise RuntimeError('Model weights changed during experiment')
    write_json(output / 'report.json', report)
    print(json.dumps({'selected_resolution': chosen, 'test_delta_points': delta,
                      'inference_time_ratio': report['inference_time_ratio']}), flush=True)


if __name__ == '__main__':
    main()
