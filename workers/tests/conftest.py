import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers"))

from jobhunt.profile import compile_profile  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="session")
def profile():
    return compile_profile(yaml.safe_load((ROOT / "profile.example.yaml").read_text(encoding="utf-8")))


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_json(name: str):
    return json.loads(fixture_bytes(name))
