"""Input isolation checks for the Qt slope workflow, without a display or external solver."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from flac3d_workflow.cases import defaults
from flac3d_workflow.examples import layered_case


@pytest.fixture
def strength(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "ui_engineering"))
    import strength

    return strength


def as_case(raw):
    return SimpleNamespace(road=False, kind="slope", raw=raw)


def test_single_selected_layer(strength):
    kind, raw = layered_case("fitted")
    original = deepcopy(raw)
    draft = strength.duplicate(kind, raw, 1, "70.25", "20")
    assert raw == original
    assert strength.changed_layer(as_case(raw), as_case(draft.raw)) == 1
    assert draft.after == (70.25, 20)
    assert strength.strengths(draft.raw, 1) == draft.after
    assert draft.raw["strata"][0] == raw["strata"][0]
    assert draft.raw["strata"][2] == raw["strata"][2]
    draft.raw["strata"][0]["density"] += 1
    assert raw == original
    assert strength.changed_layer(as_case(raw), as_case(draft.raw)) is None


def test_homogeneous_and_unchanged_field(strength):
    raw = defaults("slope")
    raw.update(cohesion="118", friction="28", probes=[[10, 20]])
    draft = strength.duplicate("slope", raw, 0, "118.0", "24.5")
    assert draft.raw["cohesion"] == "118"
    assert draft.raw["friction"] == 24.5
    assert strength.changed_layer(as_case(raw), as_case(draft.raw)) == 0
    assert raw["friction"] == "28"
    draft.raw["probes"][0][0] += 5
    assert raw["probes"] == [[10, 20]]
    assert strength.changed_layer(as_case(raw), as_case(draft.raw)) is None


@pytest.mark.parametrize(
    "c,phi",
    [
        ("0", "30"),
        ("20", "61"),
        ("", "25"),
        ("NaN", "25"),
        ("1e999", "25"),
        ("5", "inf"),
        ("150.00", "30"),
        ("15_0", "22"),
    ],
)
def test_invalid_or_identical_copies(strength, c, phi):
    with pytest.raises(ValueError):
        strength.duplicate("slope", defaults("slope"), 0, c, phi)


def test_material_dependencies_and_selection(strength):
    raw = defaults("slope")
    raw["dilation"] = 20
    with pytest.raises(ValueError, match="剪胀角"):
        strength.duplicate("slope", raw, 0, "60", "15")
    raw.update(tension=1, dilation=0)
    with pytest.raises(ValueError, match="抗拉强度"):
        strength.duplicate("slope", raw, 0, "60", "30")
    with pytest.raises(ValueError, match="岩层"):
        strength.duplicate("slope", raw, -1, "60", "30")
    with pytest.raises(ValueError, match="边坡"):
        strength.duplicate("road", defaults("road"), 0, "60", "30")
