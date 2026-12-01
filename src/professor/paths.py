"""Locate bundled data directories (cost cards, scenarios) in a checkout or an installed wheel."""

from pathlib import Path

_PACKAGE_DATA = Path(__file__).resolve().parent / "_data"
_REPO_ROOT = Path(__file__).resolve().parents[2]


def data_dir(name: str) -> Path:
    """Return the directory ``name`` (e.g. ``"cost_cards"``) from the wheel or the repo root."""
    packaged = _PACKAGE_DATA / name
    if packaged.is_dir():
        return packaged
    return _REPO_ROOT / name


def default_cards_dir() -> Path:
    """Directory holding the shipped cost cards."""
    return data_dir("cost_cards")


def default_scenarios_dir() -> Path:
    """Directory holding the shipped scenario definitions."""
    return data_dir("scenarios")


def default_detections_dir() -> Path:
    """Directory holding the shipped Sigma rules and their log samples."""
    return data_dir("detections")
