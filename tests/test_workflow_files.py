"""Every workflow file reads as YAML and names its jobs: a stray apostrophe stopped the industry job on 28 Dec 2026, silently."""
from pathlib import Path

import pytest

yaml = pytest.importorskip('yaml')
FILES = sorted((Path(__file__).resolve().parent.parent / '.github' / 'workflows').glob('*.yml'))


@pytest.mark.parametrize('f', FILES, ids=lambda f: f.name)
def test_workflow_reads(f):
    d = yaml.safe_load(f.read_text())
    assert d.get('jobs') and (d.get('on') or d.get(True))      # YAML reads the key `on` as true
