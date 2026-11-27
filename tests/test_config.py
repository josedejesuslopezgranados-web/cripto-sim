"""La configuración de ejemplo coincide con los valores por defecto y no contiene secretos."""
import tomllib
from pathlib import Path

from app.config import DEFAULTS, EDITABLE, validate_setting

ROOT = Path(__file__).resolve().parent.parent


def test_example_config_matches_defaults():
    ex = tomllib.loads((ROOT / "config.example.toml").read_text(encoding="utf-8"))
    assert set(ex) == set(DEFAULTS)
    for sect, vals in DEFAULTS.items():
        assert set(ex[sect]) == set(vals), sect
        for k, v in vals.items():
            assert ex[sect][k] == v, f"{sect}.{k}"


def test_no_secrets_in_example():
    ex = tomllib.loads((ROOT / "config.example.toml").read_text(encoding="utf-8"))
    keys = {k.lower() for sect in ex.values() for k in sect}
    assert not {k for k in keys if any(w in k for w in ("key", "secret", "password", "token"))}


def test_every_editable_key_validates_its_default():
    for k in EDITABLE:
        s, _, kk = k.partition(".")
        validate_setting(k, DEFAULTS[s][kk])
