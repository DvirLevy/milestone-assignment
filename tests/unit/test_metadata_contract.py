"""The Terraform tags and the cleanup CLI must follow one metadata contract."""

import re
from pathlib import Path

import pytest
from tools.cleanup.cli import DEFAULT_NAME_PREFIX, DEFAULT_PURPOSE
from tools.cleanup.expiration import MAX_TTL_HOURS
from tools.cleanup.resources import REQUIRED_TAGS

TERRAFORM_DIR = Path("terraform")


def _variable_default(name: str) -> str:
    text = (TERRAFORM_DIR / "variables.tf").read_text(encoding="utf-8")
    block = re.search(rf'variable "{name}" \{{(.*?)\n\}}', text, re.DOTALL)
    assert block, f"variable {name} not found"
    default = re.search(r'default\s*=\s*"?([^"\n]+)"?', block.group(1))
    assert default, f"variable {name} has no default"
    return default.group(1).strip()


def _tag_block() -> str:
    text = (TERRAFORM_DIR / "main.tf").read_text(encoding="utf-8")
    block = re.search(r"tags = \{(.*?)\n  \}", text, re.DOTALL)
    assert block, "tags map not found in main.tf"
    return block.group(1)


def test_terraform_default_name_prefix_matches_cleanup_default() -> None:
    assert _variable_default("name_prefix") == DEFAULT_NAME_PREFIX


def test_terraform_default_purpose_matches_cleanup_default() -> None:
    assert _variable_default("purpose") == DEFAULT_PURPOSE


@pytest.mark.parametrize("tag", REQUIRED_TAGS)
def test_every_tag_the_cleanup_requires_is_written_by_terraform(tag: str) -> None:
    assert re.search(rf"^\s*{tag}\s*=", _tag_block(), re.MULTILINE), tag


def test_terraform_writes_ttl_as_a_string_of_whole_hours() -> None:
    assert "tostring(var.ttl_hours)" in _tag_block()


def test_terraform_default_ttl_is_within_the_cleanup_supported_range() -> None:
    assert 1 <= int(_variable_default("ttl_hours")) <= MAX_TTL_HOURS


def test_terraform_creation_time_comes_from_time_static_rfc3339() -> None:
    assert "time_static.creation.rfc3339" in _tag_block()
