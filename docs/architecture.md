# Solver boundary

The only shipped backend is FLAC3D. The application runs the user's separately installed console. No vendor runtime, license or native save is part of the package.

## Offline model

Use metres, pascals, kg/m³ and degrees. The immutable slope specification validates geometry, material parameters, mesh scale and solve limits. The adapter owns the mesh layout, native commands and convergence interpretation.

~~~python
from dataclasses import asdict
from pathlib import Path
from flac3d_workflow.core import SlopeSpec
from flac3d_workflow.solvers import resolve

spec = SlopeSpec(height=30, width=60, cohesion=150000, young=1e8)
print(spec.run, spec.bench)
backend = resolve("flac3d")
backend.require("generate", "slope")
backend.generate("slope", asdict(spec), Path("model.dat"))
~~~

Loading the core, listing solver names, inspecting the geometry and writing a history report do not load the adapter. Script generation loads the Python adapter only. Solve, batch, strength reduction and extraction from native saves require the console.

## Extension contract

Register a trusted factory with solvers.register(name, factory) before calling the CLI or resolve. Registration is process-local. The CLI accepts registered names only. It never loads arbitrary modules from a case file. Backend defines the positional arguments for each callback.

- Declare templates and a default script filename. Implement generate and solve. Return a core.SolverResult with explicit success and status. A zero exit code alone does not establish convergence.
- Leave unsupported callbacks unset. Call require before dispatch. The CLI checks capability and template before writing output.
- Batch receives an iterable of parameter dictionaries. Return total, success, failure and total_duration and write summary.csv. Protect previous runs.
- FoS returns factor_of_safety, stable and unstable. Document the method and validate the numerical bounds against an independent benchmark before enabling it.
- Fields returns zones, candidate_zones and boundary_contact and writes model.html. The current brick renderer expects the documented local node order in fields.FACES and FLAC3D state bits. Map these explicitly or implement a separate renderer. Native saves are backend-specific.

Legacy Python imports remain available. Existing --flac3d-path calls also work. Only the slope workflow has live acceptance coverage. Other legacy templates are experimental.
