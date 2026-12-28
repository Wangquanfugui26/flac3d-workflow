"""Shared slope inputs in SI units with angles in degrees."""

import math
from dataclasses import asdict, dataclass, fields
from typing import Mapping


@dataclass(frozen=True)
class SlopeSpec:
    height: float = 30.0
    angle: float = 45.0
    width: float = 60.0
    depth: float = 20.0
    cohesion: float = 25000.0
    friction: float = 30.0
    dilation: float = 0.0
    tensile: float = 0.0
    density: float = 2500.0
    young: float = 1e7
    poisson: float = 0.25
    converge_ratio: float = 1e-5
    max_steps: int = 10000
    mesh_scale: int = 1
    density_level: int = 1
    top_inclusive: bool = False
    platforms: tuple[float, ...] = ()

    terrain: tuple[tuple[float, float], ...] = ()
    # Optional (vertical rise, face angle) in order from toe to crest.
    bench_faces: tuple[tuple[float, float], ...] = ()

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
        if type(p.pop("top_inclusive")) is not bool or (self.top_inclusive and not self.platforms):
            raise ValueError("Expected a platform for a finite top")
        if type(self.density_level) is not int or self.density_level not in (0, 1, 2):
            raise ValueError("Invalid mesh density")
        terrain = p.pop("terrain")
        if not isinstance(terrain, (tuple, list)):
            raise ValueError("Expected surface coordinates")
        if terrain:
            if (
                self.platforms
                or not 2 <= len(terrain) <= 60
                or any(
                    not isinstance(pair, (tuple, list))
                    or len(pair) != 2
                    or any(type(a) not in (int, float) or not math.isfinite(a) for a in pair)
                    for pair in terrain
                )
            ):
                raise ValueError("Invalid terrain")
            if (
                terrain[0][0] != 0
                or min(z for x, z in terrain) != 0
                or max(z for x, z in terrain) != self.height
                or any(b[0] <= a[0] for a, b in zip(terrain, terrain[1:]))
            ):
                raise ValueError("Check local coordinates and height")
        object.__setattr__(self, "terrain", tuple(map(tuple, terrain)))
        widths = p.pop("platforms")
        if (
            not isinstance(widths, (tuple, list))
            or len(widths) > 32
            or any(type(w) not in (int, float) or not math.isfinite(w) or w <= 0 for w in widths)
        ):
            raise ValueError("Use up to 32 positive platform widths from toe to crest")
        object.__setattr__(self, "platforms", tuple(widths))
        faces = p.pop("bench_faces")
        if not isinstance(faces, (tuple, list)) or (
            faces
            and (
                len(faces) != len(widths)
                or any(
                    not isinstance(face, (tuple, list))
                    or len(face) != 2
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in face)
                    or face[0] <= 0
                    or not 0 < face[1] < 90
                    for face in faces
                )
            )
        ):
            raise ValueError("Provide one positive rise and angle per bench")
        object.__setattr__(self, "bench_faces", tuple(map(tuple, faces)))
        for key, value in p.items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key} must be a finite number")
        if min(p[k] for k in ("height", "width", "depth", "young", "density")) <= 0:
            raise ValueError("Dimensions, density and Young's modulus must be positive")
        if not (
            0 < p["angle"] < 90
            and -1 < p["poisson"] < 0.5
            and 0 <= p["dilation"] <= p["friction"] < 90
            and min(p["cohesion"], p["tensile"]) >= 0
        ):
            raise ValueError("Invalid slope angle or material properties")
        if not (0 < p["converge_ratio"] < 1 and type(p["max_steps"]) is int and p["max_steps"] > 0):
            raise ValueError("Invalid solve limits")
        scale = p["mesh_scale"]
        if type(scale) is not int or not 1 <= scale <= 3:
            raise ValueError("mesh_scale must be 1, 2 or 3")
        if faces and not math.isclose(sum(h for h, _ in faces), self.height):
            raise ValueError("Bench rises must sum to the total height")
        if math.radians(self.angle) == 0 or self.run + sum(self.platforms) >= self.width:
            raise ValueError("Width must exceed horizontal slope run")

    @property
    def run(self) -> float:
        if self.terrain:
            return self.terrain[-1][0]
        if self.bench_faces:
            return sum(h / math.tan(math.radians(a)) for h, a in self.bench_faces)
        return self.height / math.tan(math.radians(self.angle))

    @property
    def overall_angle(self) -> float:
        """Toe-to-crest inclination of a benched or single-face slope."""
        if self.terrain:
            raise ValueError("Free profiles require explicit toe and crest points")
        return math.degrees(math.atan2(self.height, self.run + sum(self.platforms[:-1])))

    @property
    def bench(self) -> float:
        return (self.width - self.run - sum(self.platforms)) / (1 if self.top_inclusive else 2)

    @property
    def profile(self) -> tuple[tuple[float, float], ...]:
        """Surface vertices in metres above the base, including both margins."""
        if self.terrain:
            pts = [(x + self.bench, z + self.height / 2) for x, z in self.terrain]
            return tuple([(0.0, pts[0][1]), *pts, (self.width, pts[-1][1])])
        x, z = self.bench, self.height / 2
        points = [(0.0, z), (x, z)]
        count = len(self.platforms) or 1
        for i, width in enumerate(self.platforms or (0.0,)):
            if self.bench_faces:
                rise, angle = self.bench_faces[i]
                x += rise / math.tan(math.radians(angle))
                z += rise
            else:
                x += self.run / count
                z += self.height / count
            points.append((x, z))
            if width:
                x += width
                points.append((x, z))
        if self.top_inclusive:
            return tuple(points)
        return tuple(points + [(self.width, z)])
