"""Tests de l'outil qui modifie les fichiers values-*.yaml (utilisé par la CI/CD)."""
from pathlib import Path

import pytest
import yaml

from gitops_set import get_values, set_values

ROOT = Path(__file__).resolve().parents[1]

SAMPLE = """\
canary:
  enabled: false   # gitops:production.canary.enabled
  image:
    tag: ""   # gitops:production.canary.tag
  weight: 10   # gitops:production.canary.weight
  replicas: 1      # pas de marqueur : non modifiable
"""


def test_set_and_get(tmp_path):
    f = tmp_path / "values.yaml"
    f.write_text(SAMPLE)
    changed = set_values(f, {"production.canary.enabled": "true", "production.canary.tag": "1.1.0-abc1234",
                             "production.canary.weight": "50"})
    assert len(changed) == 3
    data = yaml.safe_load(f.read_text())
    assert data["canary"] == {"enabled": True, "image": {"tag": "1.1.0-abc1234"}, "weight": 50, "replicas": 1}
    assert get_values(f)["production.canary.tag"] == "1.1.0-abc1234"
    assert "# pas de marqueur" in f.read_text()


def test_unknown_key_is_rejected(tmp_path):
    f = tmp_path / "values.yaml"
    f.write_text(SAMPLE)
    with pytest.raises(KeyError):
        set_values(f, {"production.canary.replicas": "5"})


@pytest.mark.parametrize("name", ["values-staging.yaml", "values-production.yaml"])
def test_real_values_files_have_markers_and_parse(name):
    path = ROOT / "helm" / "fraud-sms" / name
    yaml.safe_load(path.read_text())
    assert get_values(path), f"aucun marqueur gitops dans {name}"
