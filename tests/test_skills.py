"""Contract của mọi skill trong skills/*/SKILL.md (Task 5, đặc tả mục 4.2)."""

import re
from pathlib import Path

import pytest
import yaml

from agent.tools.web import check_skill_safety, load_safe_skill

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
SKILL_FILES = sorted(SKILLS_DIR.glob("*/SKILL.md"))
REQUIRED_SECTIONS = [
    "Khi nào dùng", "Đầu vào", "Đầu ra", "Các bước", "Ràng buộc",
    "Ví dụ đúng", "Ví dụ sai", "Final check",
]


def frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "thiếu frontmatter YAML ở đầu file"
    return yaml.safe_load(match.group(1)) or {}


def test_uc03_skills_exist():
    names = {path.parent.name for path in SKILL_FILES}
    assert {"prompt-set", "brand-voice", "geo-outline"} <= names


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.parent.name)
def test_skill_has_full_contract(path: Path):
    text = path.read_text(encoding="utf-8")
    meta = frontmatter(text)
    assert meta.get("name") == path.parent.name
    assert str(meta.get("description", "")).strip()
    for section in REQUIRED_SECTIONS:
        assert re.search(rf"^## {section}\s*$", text, re.MULTILINE), f"thiếu mục {section}"
    assert "```" not in text, "skill không được chứa khối code"


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.parent.name)
def test_real_skills_pass_check_skill_safety(path: Path):
    """Mọi skill thật trong skills/*/SKILL.md phải qua check_skill_safety với 0 lỗi."""
    content = path.read_text(encoding="utf-8")
    errors = check_skill_safety(content, skill_name=path.parent.name)
    assert errors == [], f"Skill '{path.parent.name}' vi phạm an toàn: {errors}"
    loaded = load_safe_skill(path)
    assert loaded == content

