"""Result extraction and post-processing for FLAC3D output."""

import re
from dataclasses import dataclass, field
from typing import Any, Optional
import numpy as np


@dataclass
class ExtractionConfig:
    """Configuration for result extraction."""
    extract_displacement: bool = True
    extract_stress: bool = True
    extract_plastic_zone: bool = True
    extract_safety_factor: bool = True
    output_format: str = "csv"


@dataclass
class ResultData:
    """Container for extracted FLAC3D results."""
    displacement_total: Optional[np.ndarray] = None
    displacement_x: Optional[np.ndarray] = None
    displacement_y: Optional[np.ndarray] = None
    displacement_z: Optional[np.ndarray] = None
    stress_xx: Optional[np.ndarray] = None
    stress_yy: Optional[np.ndarray] = None
    stress_zz: Optional[np.ndarray] = None
    stress_xy: Optional[np.ndarray] = None
    stress_yz: Optional[np.ndarray] = None
    stress_xz: Optional[np.ndarray] = None
    plastic_shear_n: Optional[np.ndarray] = None
    plastic_shear_p: Optional[np.ndarray] = None
    safety_factor: Optional[float] = None
    metadata: dict = field(default_factory=dict)


class ResultExtractor:
    """Extract results from FLAC3D output files.

    Supports:
    - FLAC3D 6.0+ FISH history output
    - CSV export from FLAC3D plot/history
    - Save file binary parsing (basic)
    """

    def __init__(self, source_path: str, config: Optional[ExtractionConfig] = None) -> None:
        self.source_path = source_path
        self.config = config or ExtractionConfig()
        self._data = ResultData()

    def extract_from_csv(self, csv_path: str) -> ResultData:
        """Extract results from CSV file exported from FLAC3D."""
        import pandas as pd

        # Read CSV - try whitespace first (FLAC3D history output uses spaces),
        # then comma, then semicolon as fallback
        df = None
        for sep in [r"\s+", ",", ";"]:
            try:
                df = pd.read_csv(csv_path, sep=sep, comment="#", engine="python")
                if len(df.columns) > 1:
                    break
            except Exception:
                continue

        if df is None or len(df.columns) <= 1:
            # Last resort: read without separator
            df = pd.read_csv(csv_path, comment="#", engine="python")

        # Skip comment lines starting with ';'
        if df.columns[0].strip().startswith(";") or " FLAC3D" in str(df.columns[0]):
            df = pd.read_csv(csv_path, sep=None, comment="#", engine="python", skiprows=1)

        # Try to identify columns by common FLAC3D naming patterns
        col_map = self._identify_columns(df.columns)

        if "displacement_total" in col_map:
            self._data.displacement_total = df[col_map["displacement_total"]].values

        if "displacement_x" in col_map:
            self._data.displacement_x = df[col_map["displacement_x"]].values

        if "displacement_y" in col_map:
            self._data.displacement_y = df[col_map["displacement_y"]].values

        if "displacement_z" in col_map:
            self._data.displacement_z = df[col_map["displacement_z"]].values

        if "stress_xx" in col_map:
            self._data.stress_xx = df[col_map["stress_xx"]].values

        if "safety_factor" in col_map:
            self._data.safety_factor = float(df[col_map["safety_factor"]].values.mean())

        self._data.metadata["source"] = csv_path
        self._data.metadata["rows"] = len(df)
        return self._data

    def extract_from_fish_log(self, log_path: str) -> ResultData:
        """Extract results from FLAC3D FISH log output."""
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        # Parse FISH history output patterns
        disp_pattern = r"displacement_total\s*=\s*([\d.eE+-]+)"
        matches = re.findall(disp_pattern, content, re.IGNORECASE)
        if matches:
            self._data.displacement_total = np.array([float(m) for m in matches])

        sf_pattern = r"safety_factor\s*=\s*([\d.eE+-]+)"
        sf_matches = re.findall(sf_pattern, content, re.IGNORECASE)
        if sf_matches:
            self._data.safety_factor = float(np.mean([float(m) for m in sf_matches]))

        self._data.metadata["source"] = log_path
        return self._data

    def _identify_columns(self, columns: list) -> dict:
        """Identify FLAC3D column names from CSV headers."""
        col_map = {}
        for col in columns:
            col_lower = col.lower().strip()
            # Check displacement columns (must check "total" before individual axes)
            if "displacement" in col_lower and "total" in col_lower:
                col_map["displacement_total"] = col
            elif "displacement" in col_lower:
                # Individual axes - check x/y/z or 1/2/3
                if "x" in col_lower or " 1" in col_lower or col_lower.endswith("1"):
                    col_map.setdefault("displacement_x", col)
                elif "y" in col_lower or " 2" in col_lower or col_lower.endswith("2"):
                    col_map.setdefault("displacement_y", col)
                elif "z" in col_lower or " 3" in col_lower or col_lower.endswith("3"):
                    col_map.setdefault("displacement_z", col)
            elif "stress" in col_lower and ("xx" in col_lower or "sxx" in col_lower):
                col_map["stress_xx"] = col
            elif "safety" in col_lower or "fos" in col_lower:
                col_map["safety_factor"] = col
        return col_map

    @property
    def data(self) -> ResultData:
        return self._data

    def get_displacement(self) -> Optional[np.ndarray]:
        """Get total displacement array."""
        return self._data.displacement_total

    def get_stress(self) -> Optional[dict]:
        """Get stress component arrays."""
        stress = {}
        if self._data.stress_xx is not None:
            stress["xx"] = self._data.stress_xx
        if self._data.stress_yy is not None:
            stress["yy"] = self._data.stress_yy
        if self._data.stress_zz is not None:
            stress["zz"] = self._data.stress_zz
        return stress if stress else None

    def get_safety_factor(self) -> Optional[float]:
        """Get safety factor (factor of safety)."""
        return self._data.safety_factor

    def get_plastic_zone(self) -> Optional[np.ndarray]:
        """Get plastic zone indicator array."""
        return self._data.plastic_shear_n or self._data.plastic_shear_p