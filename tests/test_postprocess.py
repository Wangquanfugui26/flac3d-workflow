"""Tests for postprocess module — result extraction."""

import pytest
import tempfile
from pathlib import Path
import numpy as np

from flac3d_workflow.postprocess import ResultExtractor, ExtractionConfig, ResultData


class TestResultExtractor:
    """Test result extraction."""

    def test_extraction_config_defaults(self):
        """Test default extraction configuration."""
        config = ExtractionConfig()

        assert config.extract_displacement
        assert config.extract_stress
        assert config.extract_plastic_zone
        assert config.output_format == "csv"

    def test_extract_from_csv_with_displacement(self):
        """Test CSV extraction with displacement data."""
        csv_content = """; FLAC3D History Output
step; displacement_total; stress_xx
1; 0.001; 100000
2; 0.002; 200000
3; 0.005; 300000
4; 0.010; 400000
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write(csv_content)
            temp_path = f.name

        try:
            extractor = ResultExtractor(temp_path)
            data = extractor.extract_from_csv(temp_path)

            assert data.displacement_total is not None
            assert len(data.displacement_total) == 4
            assert data.displacement_total[0] == pytest.approx(0.001)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_extract_from_csv_with_safety_factor(self):
        """Test CSV extraction with safety factor."""
        csv_content = """step;safety_factor
1;1.85
2;1.72
3;1.60
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write(csv_content)
            temp_path = f.name

        try:
            extractor = ResultExtractor(temp_path)
            data = extractor.extract_from_csv(temp_path)

            assert data.safety_factor is not None
            assert data.safety_factor == pytest.approx(1.723, rel=0.01)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    def test_result_data_container(self):
        """Test ResultData container."""
        data = ResultData()
        data.displacement_total = np.array([1.0, 2.0, 3.0])
        data.safety_factor = 1.5

        assert len(data.displacement_total) == 3
        assert data.safety_factor == 1.5

    def test_extract_from_fish_log(self):
        """Test FISH log extraction."""
        log_content = """
 FLAC3D 6.00
 ...
 compute_fos:
   displacement_total = 0.015
   safety_factor = 1.45
 ...
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
            f.write(log_content)
            temp_path = f.name

        try:
            extractor = ResultExtractor(temp_path)
            data = extractor.extract_from_fish_log(temp_path)

            assert data.displacement_total is not None
            assert data.safety_factor is not None
        finally:
            Path(temp_path).unlink(missing_ok=True)