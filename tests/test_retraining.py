"""Alias posés selon l'origine de l'entraînement (déploiement ou réentraînement planifié)."""
from fraudsms.registry import aliases_for


def test_deploy_training_gets_commit_alias():
    assert aliases_for(["challenger"], "abc1234", scheduled=False) == ["challenger", "git_abc1234"]


def test_scheduled_retraining_keeps_commit_alias_untouched():
    assert aliases_for(["challenger"], "abc1234", scheduled=True) == ["challenger"]
