"""
Minimal smoke test — exercises the qualification scoring logic in isolation
(no database or LLM calls needed).
"""
import pytest
from app.agents.qualification import (
    ICP, _score_size, _score_school_type, _to_priority
)
from app.models.db import School, SchoolType, BoardType, LeadPriority


def _make_school(**kwargs) -> School:
    defaults = dict(
        id="test-id",
        name="Test School",
        city="Bengaluru",
        state="Karnataka",
        board=BoardType.CBSE,
        school_type=SchoolType.PRIVATE,
    )
    defaults.update(kwargs)
    s = School.__new__(School)
    for k, v in defaults.items():
        setattr(s, k, v)
    return s


def test_size_score_ideal():
    school = _make_school(student_strength=1000)
    assert _score_size(school) == 100.0


def test_size_score_too_small():
    school = _make_school(student_strength=100)
    assert _score_size(school) == 20.0


def test_size_score_unknown():
    school = _make_school(student_strength=None)
    assert _score_size(school) == 40.0


def test_school_type_private():
    school = _make_school(school_type=SchoolType.PRIVATE)
    assert _score_school_type(school) == 100.0


def test_school_type_government():
    school = _make_school(school_type=SchoolType.GOVERNMENT)
    assert _score_school_type(school) == 20.0


def test_priority_routing():
    assert _to_priority(85) == LeadPriority.HIGH
    assert _to_priority(65) == LeadPriority.MEDIUM
    assert _to_priority(45) == LeadPriority.LOW
