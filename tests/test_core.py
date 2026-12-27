"""Tests for core module — model generation and FISH script building."""

import pytest
import json
import tempfile
from pathlib import Path

from flac3d_workflow.core import ModelGenerator, FishScript, FishBuilder, ParamManager


class TestFishScript:
    """Test FISH script generation."""

    def test_fish_builder_basic(self):
        """Test basic FISH builder construction."""
        builder = FishBuilder()
        builder.title("Test Model")
        builder.author("Test Author")
        builder.add_command("gen zone brick size 10 10 10")
        builder.add_command("solve")

        script = builder.build()
        result = script.to_string()

        assert "Project: Test Model" in result
        assert "Author: Test Author" in result
        assert "gen zone brick size 10 10 10" in result
        assert "solve" in result

    def test_fish_function_generation(self):
        """Test FISH function generation."""
        builder = FishBuilder()
        builder.add_function(
            name="compute_fos",
            body=["fos = c / (sigma * tan(fri))", "return fos"],
            local_vars=["fos; sigma"],
        )

        script = builder.build()
        result = script.to_string()

        assert "def compute_fos" in result
        assert "fos = c / (sigma * tan(fri))" in result
        assert "return fos" in result
        assert "end" in result

    def test_script_save(self):
        """Test saving script to file."""
        builder = FishBuilder()
        builder.title("Save Test")
        builder.add_command("test command")

        script = builder.build()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".fis", delete=False) as f:
            temp_path = f.name

        try:
            script.save(temp_path)
            content = Path(temp_path).read_text(encoding="utf-8")
            assert "Save Test" in content
            assert "test command" in content
        finally:
            Path(temp_path).unlink(missing_ok=True)


class TestModelGenerator:
    """Test parametric model generation."""

    def test_slope_generation(self):
        """Test slope model generation."""
        gen = ModelGenerator(template="slope")
        gen.set_params(height=40, angle=50, cohesion=30e3, friction=35)

        script = gen.generate()
        result = script.to_string()

        assert "Slope Stability Model" in result
        assert "40" in result  # height should appear in parameters
        assert "zone create brick" in result

    def test_tunnel_generation(self):
        """Test tunnel model generation."""
        gen = ModelGenerator(template="tunnel")
        gen.set_params(diameter=8, depth=150, cohesion=60e3)

        script = gen.generate()
        result = script.to_string()

        assert "Tunnel Model" in result
        assert "gen zone cylinder" in result

    def test_foundation_pit_generation(self):
        """Test foundation pit model generation."""
        gen = ModelGenerator(template="foundation_pit")
        gen.set_params(depth=12, width=40)

        script = gen.generate()
        result = script.to_string()

        assert "Foundation Pit Model" in result

    def test_triaxial_generation(self):
        """Test triaxial test model generation."""
        gen = ModelGenerator(template="triaxial")
        gen.set_params(confining_pressure=2e5)

        script = gen.generate()
        result = script.to_string()

        assert "Triaxial Test Model" in result

    def test_unsupported_template_raises(self):
        """Test that unsupported template raises ValueError."""
        with pytest.raises(ValueError):
            ModelGenerator(template="nonexistent")

    def test_param_update(self):
        """Test parameter update chaining."""
        gen = ModelGenerator(template="slope")
        gen.set_params(height=30).set_params(angle=45)

        assert gen.params["height"] == 30
        assert gen.params["angle"] == 45


class TestParamManager:
    """Test parameter grid management."""

    def test_add_param_and_build_grid(self):
        """Test building parameter grid."""
        pm = ParamManager()
        pm.add_param("cohesion", [20e3, 25e3, 30e3])
        pm.add_param("friction", [25.0, 30.0])

        pm.build_grid()

        assert pm.total_combinations == 6  # 3 * 2

    def test_param_set_access(self):
        """Test accessing parameter sets."""
        pm = ParamManager()
        pm.add_param("x", [1, 2])
        pm.build_grid()

        for ps in pm:
            assert "x" in ps.params
            assert ps.params["x"] in [1, 2]

    def test_save_and_load_json(self):
        """Test saving and loading parameter grid."""
        pm = ParamManager()
        pm.add_param("cohesion", [20e3, 25e3])
        pm.add_param("friction", [25.0, 30.0])
        pm.build_grid()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            temp_path = f.name

        try:
            pm.save(temp_path)
            loaded = ParamManager.load(temp_path)

            assert loaded.total_combinations == 4
            assert loaded.param_sets[0].params["cohesion"] in [20e3, 25e3]
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_load_yaml(self):
        """Test loading parameter grid from YAML."""
        yaml_content = """
cohesion:
  - 20000
  - 25000
  - 30000
friction:
  - 25
  - 30
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(yaml_content)
            temp_path = f.name

        try:
            pm = ParamManager.from_yaml(temp_path)
            assert pm.total_combinations == 6  # 3 * 2
        finally:
            Path(temp_path).unlink(missing_ok=True)