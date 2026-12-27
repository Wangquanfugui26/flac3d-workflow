"""Parametric model generator for common geotechnical engineering models."""

from dataclasses import dataclass, field
from typing import Any, Optional
from .fish_script import FishScript, FishBuilder, fish_set_param


@dataclass
class ModelParams:
    """Base parameter container for FLAC3D models."""
    params: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.params[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.params[key] = value

    def update(self, **kwargs: Any) -> "ModelParams":
        self.params.update(kwargs)
        return self


class ModelGenerator:
    """Generate parametric FLAC3D models for common geotechnical scenarios."""

    SUPPORTED_TEMPLATES = ["slope", "tunnel", "foundation_pit", "triaxial"]

    def __init__(self, template: str = "slope") -> None:
        if template not in self.SUPPORTED_TEMPLATES:
            raise ValueError(f"Unsupported template: {template}. Supported: {self.SUPPORTED_TEMPLATES}")
        self.template = template
        self._params = ModelParams()
        self._script: Optional[FishScript] = None

    def set_params(self, **kwargs: Any) -> "ModelGenerator":
        """Set model parameters."""
        self._params.update(**kwargs)
        return self

    @property
    def params(self) -> ModelParams:
        return self._params

    def generate(self) -> Optional[FishScript]:
        """Generate FLAC3D FISH script based on template and parameters."""
        if self.template == "slope":
            self._script = self._generate_slope()
        elif self.template == "tunnel":
            self._script = self._generate_tunnel()
        elif self.template == "foundation_pit":
            self._script = self._generate_foundation_pit()
        elif self.template == "triaxial":
            self._script = self._generate_triaxial()
        return self._script

    def _generate_slope(self) -> FishScript:
        """Create a uniformly refinable teaching mesh for FLAC3D 7."""
        import math

        defaults = dict(height=30., angle=45., width=60., depth=20.,
                        cohesion=25000., friction=30., dilation=0., tensile=0.,
                        density=2500., young=1e7, poisson=.25,
                        converge_ratio=1e-5, max_steps=10000, mesh_scale=1)
        unknown = self._params.params.keys() - defaults.keys()
        if unknown:
            raise ValueError(f"Unknown slope parameters: {sorted(unknown)}")
        p = {key: self._params.get(key, value) for key, value in defaults.items()}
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
        h, w, d = p["height"], p["width"], p["depth"]
        run = h / math.tan(math.radians(p["angle"]))
        if run >= w:
            raise ValueError("Width must exceed horizontal slope run")
        bench = (w - run) / 2
        # Two cells per bench, eight across the incline. Keep a half-height base.
        commands = f"""; Slope Stability Model - geometry and gravity loading only
model new
model large-strain off
zone create brick size {12*scale} {2*scale} {8*scale} point 1 (12,0,0) point 2 (0,{d},0) point 3 (0,0,8)
fish define shape_mesh
    loop foreach local g gp.list
        local i = gp.pos.x(g)
        local f = math.max(0.0,math.min(1.0,(i-2.0)/8.0))
        gp.pos.x(g) = (i-8.0*f)*{bench/2}+f*{run}
        gp.pos.z(g) = gp.pos.z(g)/8.0*({h/2}+f*{h})
    endloop
end
[shape_mesh]
[io.out('zones=' + string(zone.num))]
[io.out('crest=' + string(gp.pos(gp.near(vector({bench+run},{d/2},{1.5*h})))))]
zone cmodel assign mohr-coulomb
zone property young {p['young']} poisson {p['poisson']} cohesion {p['cohesion']} friction {p['friction']} dilation {p['dilation']} tension {p['tensile']}
zone initialize density {p['density']}
zone gridpoint fix velocity-x range position-x 0
zone gridpoint fix velocity-x range position-x {w}
zone gridpoint fix velocity-y range position-y 0
zone gridpoint fix velocity-y range position-y {d}
zone gridpoint fix velocity range position-z 0
model gravity 9.81
zone history displacement-z position ({bench+run},{d/2},{1.5*h})
model solve ratio-average {p['converge_ratio']} cycles {p['max_steps']}
[io.out('stop_cycle=' + string(global.step))]
[io.out('crest_z_m=' + string(gp.disp.z(gp.near(vector({bench+run},{d/2},{1.5*h})))))]
history export 1 file 'crest.his' truncate
model save 'slope'
program quit"""
        return FishScript(commands=commands.splitlines())

    def _generate_tunnel(self) -> FishScript:
        """Generate tunnel model."""
        builder = FishBuilder()
        builder.title("Tunnel Model")
        builder.description(f"Parametric tunnel model: diameter={self._params.get('diameter', 6)}m, "
                          f"depth={self._params.get('depth', 100)}m")

        diameter = self._params.get("diameter", 6.0)
        depth = self._params.get("depth", 100.0)
        length = self._params.get("length", 30.0)
        radius = diameter / 2.0

        # Material parameters
        cohesion = self._params.get("cohesion", 50e3)
        friction = self._params.get("friction", 35.0)
        dilation = self._params.get("dilation", 0.0)
        density = self._params.get("density", 2600.0)
        young = self._params.get("young", 5e7)
        poisson = self._params.get("poisson", 0.25)

        builder.add_command(f"; Tunnel diameter: {diameter}m, depth: {depth}m")
        builder.add_command(f"gen zone cylinder rad {radius} height {length} "
                          f"cyl orient 1 0 0")
        builder.add_command("")

        builder.add_command("; Surrounding rock")
        builder.add_command(f"prop coh {cohesion} fri {friction} dil {dilation} "
                          f"dens {density} young {young} pois {poisson}")
        builder.add_command("")

        builder.add_command("; Boundary conditions")
        builder.add_command("fix all range x 0 0.1")
        builder.add_command("fix all range x 29.9 30.1")
        builder.add_command("fix y range y 0 0.1")
        builder.add_command("")

        builder.add_command("; Excavate tunnel")
        builder.add_command(f"model null range x 15-{radius} 15+{radius} "
                          f"y 15-{radius} 15+{radius} z 0 {length}")
        builder.add_command("")

        builder.add_command("; Support (liner)")
        liner_thickness = self._params.get("liner_thickness", 0.3)
        liner_cohesion = self._params.get("liner_cohesion", 20e6)
        liner_young = self._params.get("liner_young", 30e9)
        builder.add_command(f"prop lin=1 coh {liner_cohesion} young {liner_young} "
                          f"thick {liner_thickness}")
        builder.add_command("")

        builder.add_command("solve")
        builder.add_footer("; Generated by flac3d-workflow v0.3.0")
        return builder.build()

    def _generate_foundation_pit(self) -> FishScript:
        """Generate foundation pit (excavation) model."""
        builder = FishBuilder()
        builder.title("Foundation Pit Model")
        builder.description(f"Excavation model: depth={self._params.get('depth', 10)}m")

        depth = self._params.get("depth", 10.0)
        width = self._params.get("width", 30.0)
        length = self._params.get("length", 40.0)

        # Soil parameters
        cohesion = self._params.get("cohesion", 20e3)
        friction = self._params.get("friction", 25.0)
        density = self._params.get("density", 1900.0)
        young = self._params.get("young", 1e7)
        poisson = self._params.get("poisson", 0.30)

        builder.add_command(f"; Pit dimensions: {width}m x {length}m x {depth}m")
        builder.add_command("gen zone brick size 15 20 10")
        builder.add_command("")

        builder.add_command("; Soil properties")
        builder.add_command(f"prop coh {cohesion} fri {friction} dens {density} "
                          f"young {young} pois {poisson}")
        builder.add_command("")

        builder.add_command("; Excavate pit")
        builder.add_command(f"model null range z {depth} 20")
        builder.add_command("")

        builder.add_command("; Retaining wall")
        wall_thickness = self._params.get("wall_thickness", 0.5)
        builder.add_command(f"struct pile gshape 0.5 0.5 {length} "
                          f"range x 0.5 {length}")
        builder.add_command("")

        builder.add_command("solve")
        builder.add_footer("; Generated by flac3d-workflow v0.3.0")
        return builder.build()

    def _generate_triaxial(self) -> FishScript:
        """Generate triaxial test model for parameter back-analysis."""
        builder = FishBuilder()
        builder.title("Triaxial Test Model")
        builder.description("Triaxial compression test simulation")

        specimen_radius = self._params.get("specimen_radius", 0.05)
        specimen_height = self._params.get("specimen_height", 0.1)
        confining_pressure = self._params.get("confining_pressure", 1e5)

        builder.add_command(f"; Specimen: radius={specimen_radius}m, height={specimen_height}m")
        builder.add_command(f"gen zone cylinder rad {specimen_radius} height {specimen_height} "
                          f"cyl orient 0 0 1")
        builder.add_command("")

        builder.add_command("; Apply confining pressure")
        builder.add_command(f"apply pres {confining_pressure} range end 1")
        builder.add_command("")

        builder.add_command("; Axial loading (displacement controlled)")
        builder.add_command(f"apply velz -0.001 range end 2")
        builder.add_command("")

        builder.add_command("solve")
        builder.add_footer("; Generated by flac3d-workflow v0.3.0")
        return builder.build()