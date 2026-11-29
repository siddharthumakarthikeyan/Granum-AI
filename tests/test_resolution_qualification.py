"""Selection must never justify a change from a tiny gain or a tied larger input."""
import importlib.util
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
try:
    spec = importlib.util.spec_from_file_location('qualify_resolution', TOOLS / 'qualify_resolution.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
finally:
    sys.path.pop(0)


def results(**scores):
    return {int(size): {'official_coco': {'AP': ap}} for size, ap in scores.items()}


def test_no_change_for_regression_or_small_gain():
    assert module.select_resolution(results(**{'640': .5, '960': .49, '1280': .504})) == 640


def test_selects_validation_winner_and_prefers_smaller_tie():
    assert module.select_resolution(results(**{'640': .5, '960': .52, '1280': .52})) == 960
    assert module.select_resolution(results(**{'640': .5, '960': .52, '1280': .54})) == 1280
