"""Visualization and reporting for FLAC3D results."""

from dataclasses import dataclass, field
from typing import Any, Optional
import numpy as np


@dataclass
class PlotConfig:
    """Configuration for plotting."""
    dpi: int = 150
    figsize: tuple[int, int] = (12, 8)
    style: str = "seaborn-v0_8-whitegrid"
    color_map: str = "jet"
    font_size: int = 12


class PlotEngine:
    """Generate plots and reports from FLAC3D results."""

    def __init__(self, config: Optional[PlotConfig] = None) -> None:
        self.config = config or PlotConfig()
        self._figs: list = []

    def _setup_matplotlib(self):
        """Import and configure matplotlib."""
        import matplotlib
        matplotlib.use("Agg")  # Non-interactive backend
        import matplotlib.pyplot as plt
        plt.style.use(self.config.style)
        plt.rcParams.update({
            "font.size": self.config.font_size,
            "figure.dpi": self.config.dpi,
        })
        return plt

    def plot_displacement_time_history(
        self,
        displacement: np.ndarray,
        time_steps: Optional[np.ndarray] = None,
        title: str = "Displacement Time History",
        save_path: Optional[str] = None,
    ) -> str:
        """Plot displacement vs time history."""
        plt = self._setup_matplotlib()

        if time_steps is None:
            time_steps = np.arange(len(displacement))

        fig, ax = plt.subplots(figsize=self.config.figsize)
        ax.plot(time_steps, displacement, "b-", linewidth=2, label="Total Displacement")
        ax.set_xlabel("Time Step")
        ax.set_ylabel("Displacement (m)")
        ax.set_title(title)
        ax.legend()
        ax.grid(True, alpha=0.3)

        fig_path = save_path or "displacement_history.png"
        fig.savefig(fig_path, bbox_inches="tight", dpi=self.config.dpi)
        plt.close(fig)
        self._figs.append(fig_path)
        return fig_path

    def plot_stress_distribution(
        self,
        stress_xx: np.ndarray,
        stress_yy: np.ndarray,
        stress_zz: np.ndarray,
        coords_x: Optional[np.ndarray] = None,
        coords_z: Optional[np.ndarray] = None,
        title: str = "Stress Distribution",
        save_path: Optional[str] = None,
    ) -> str:
        """Plot stress distribution as 2D contour."""
        plt = self._setup_matplotlib()

        fig, axes = plt.subplots(1, 3, figsize=(18, 6))

        stress_data = [
            (stress_xx, r"$\sigma_{xx}$ (Pa)"),
            (stress_yy, r"$\sigma_{yy}$ (Pa)"),
            (stress_zz, r"$\sigma_{zz}$ (Pa)"),
        ]

        for ax, (data, label) in zip(axes, stress_data):
            if coords_x is not None and coords_z is not None:
                # 2D contour plot
                X, Z = np.meshgrid(coords_x, coords_z)
                contour = ax.contourf(X, Z, data.reshape(len(coords_z), len(coords_x)),
                                    cmap=self.config.color_map, levels=20)
                fig.colorbar(contour, ax=ax, label=label)
            else:
                # Fallback: histogram
                ax.hist(data.flatten(), bins=50, edgecolor="black", alpha=0.7)
                ax.set_xlabel(label)
                ax.set_ylabel("Frequency")

            ax.set_title(label)
            ax.grid(True, alpha=0.3)

        fig.suptitle(title, fontsize=14, fontweight="bold")
        fig.tight_layout()

        fig_path = save_path or "stress_distribution.png"
        fig.savefig(fig_path, bbox_inches="tight", dpi=self.config.dpi)
        plt.close(fig)
        self._figs.append(fig_path)
        return fig_path

    def plot_safety_factor(
        self,
        safety_factors: list,
        param_names: Optional[list] = None,
        title: str = "Safety Factor Analysis",
        save_path: Optional[str] = None,
    ) -> str:
        """Plot safety factor from batch parametric analysis."""
        plt = self._setup_matplotlib()

        fig, ax = plt.subplots(figsize=self.config.figsize)

        if param_names is None:
            param_names = [f"Case {i+1}" for i in range(len(safety_factors))]

        colors = ["green" if sf >= 1.5 else "orange" if sf >= 1.0 else "red"
                  for sf in safety_factors]

        ax.barh(param_names, safety_factors, color=colors, alpha=0.7, edgecolor="black")
        ax.axvline(x=1.0, color="red", linestyle="--", linewidth=2, label="Failure (FOS=1.0)")
        ax.axvline(x=1.5, color="orange", linestyle="--", linewidth=2, label="Warning (FOS=1.5)")
        ax.set_xlabel("Factor of Safety (FOS)")
        ax.set_title(title)
        ax.legend()
        ax.grid(True, alpha=0.3, axis="x")

        fig_path = save_path or "safety_factor.png"
        fig.savefig(fig_path, bbox_inches="tight", dpi=self.config.dpi)
        plt.close(fig)
        self._figs.append(fig_path)
        return fig_path

    def export_report(
        self,
        output_path: str,
        title: str = "FLAC3D Analysis Report",
        summary: Optional[dict] = None,
        figures: Optional[list] = None,
    ) -> str:
        """Export HTML report."""
        import datetime

        figures = figures or self._figs
        summary = summary or {}

        html_parts = [
            "<!DOCTYPE html>",
            "<html><head>",
            f"<title>{title}</title>",
            "<style>",
            "body { font-family: 'Segoe UI', Arial, sans-serif; margin: 40px; background: #f5f5f5; }",
            ".container { max-width: 1200px; margin: 0 auto; background: white; padding: 30px; "
            "border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1); }",
            "h1 { color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }",
            "h2 { color: #34495e; margin-top: 30px; }",
            "table { border-collapse: collapse; width: 100%; margin: 20px 0; }",
            "th, td { border: 1px solid #ddd; padding: 12px; text-align: left; }",
            "th { background: #3498db; color: white; }",
            "tr:nth-child(even) { background: #f9f9f9; }",
            ".summary-box { background: #e8f4f8; padding: 20px; border-radius: 6px; "
            "border-left: 4px solid #3498db; }",
            "img { max-width: 100%; margin: 20px 0; border: 1px solid #ddd; }",
            ".footer { margin-top: 40px; padding-top: 20px; border-top: 1px solid #ddd; "
            "color: #7f8c8d; font-size: 14px; }",
            "</style>",
            "</head><body>",
            "<div class='container'>",
            f"<h1>{title}</h1>",
            f"<p>Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>",
        ]

        # Summary section
        if summary:
            html_parts.append("<h2>Summary</h2>")
            html_parts.append("<div class='summary-box'><table>")
            for key, value in summary.items():
                html_parts.append(f"<tr><th>{key}</th><td>{value}</td></tr>")
            html_parts.append("</table></div>")

        # Figures section
        if figures:
            html_parts.append("<h2>Figures</h2>")
            for fig_path in figures:
                html_parts.append(f"<img src='{fig_path}' alt='Figure'>")

        # Footer
        html_parts.extend([
            "<div class='footer'>",
            "<p>Generated by <strong>flac3d-workflow</strong> v0.8.0</p>",
            "<p>Apache License 2.0 | Hosted on AtomGit</p>",
            "</div>",
            "</div>",
            "</body></html>",
        ])

        html_content = "\n".join(html_parts)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return output_path

    @property
    def generated_figures(self) -> list[str]:
        return self._figs
