"""Shared slope inputs in SI units with angles in degrees."""
import math
from dataclasses import asdict, dataclass, fields
from typing import Mapping


@dataclass(frozen=True)
class SlopeSpec:
    height: float = 30.
    angle: float = 45.
    width: float = 60.
    depth: float = 20.
    cohesion: float = 25000.
    friction: float = 30.
    dilation: float = 0.
    tensile: float = 0.
    density: float = 2500.
    young: float = 1e7
    poisson: float = .25
    converge_ratio: float = 1e-5
    max_steps: int = 10000
    mesh_scale: int = 1
    platforms: tuple[float, ...] = ()

    @classmethod
    def from_mapping(cls, params: Mapping) -> "SlopeSpec":
        if not isinstance(params, Mapping) or not all(isinstance(k, str) for k in params):
            raise ValueError("Expected named slope parameters")
        unknown = set(params) - {item.name for item in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown slope parameters: {sorted(unknown)}")
        return cls(**params)

    def __post_init__(self):
        p = asdict(self)
        widths = p.pop("platforms")
        if (not isinstance(widths, (tuple, list)) or len(widths) > 32
                or any(type(w) not in (int, float) or not math.isfinite(w) or w <= 0 for w in widths)):
            raise ValueError("Use up to 32 positive platform widths from toe to crest")
        object.__setattr__(self, "platforms", tuple(widths))
        for key, value in p.items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key} must be a finite number")
        if min(p[k] for k in ("height", "width", "depth", "young", "density")) <= 0:
            raise ValueError("Dimensions, density and Young's modulus must be positive")
        if not (0 < p["angle"] < 90 and -1 < p["poisson"] < .5
                and 0 <= p["dilation"] <= p["friction"] < 90
                and min(p["cohesion"], p["tensile"]) >= 0):
            raise ValueError("Invalid slope angle or material properties")
        if not (0 < p["converge_ratio"] < 1 and type(p["max_steps"]) is int
                and p["max_steps"] > 0):
            raise ValueError("Invalid solve limits")
        scale = p["mesh_scale"]
        if type(scale) is not int or not 1 <= scale <= 3:
            raise ValueError("mesh_scale must be 1, 2 or 3")
        if math.radians(self.angle) == 0 or self.run + sum(self.platforms) >= self.width:
            raise ValueError("Width must exceed horizontal slope run")

    @property
    def run(self) -> float:
        return self.height / math.tan(math.radians(self.angle))

    @property
    def bench(self) -> float:
        return (self.width - self.run - sum(self.platforms)) / 2


    @property
    def profile(self) -> tuple[tuple[float, float], ...]:
        """Surface vertices in metres above the base, including both margins."""
        x, z = self.bench, self.height / 2
        points = [(0., z), (x, z)]
        count = len(self.platforms) or 1
        for width in self.platforms or (0.,):
            x += self.run / count
            z += self.height / count
            points.append((x, z))
            if width:
                x += width
                points.append((x, z))
        return tuple(points + [(self.width, z)])
