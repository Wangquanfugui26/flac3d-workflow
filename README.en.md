# flac3d-workflow

**[Qt/VTK workbench preview](ui_engineering/README.md#quick-start)** · Open a saved workspace, press F5 to run the selected case with a local FLAC3D installation, and inspect the new 3D fields, sections and probe histories. This Windows source preview on `develop` runs separately from the 0.20.0 desktop entry point.

**[Desktop workbench 0.20.0](docs/desktop.md)** · Run `flac3d-desktop` after installation. Import a surface profile or use the benched slope, rectangular or circular roadway examples. Edit bench heights, face angles and berm widths individually and see the overall slope angle. Inspect cells in 3D, replay recorded nodal motion, compare probes and export figures or animations. Install with `python -m pip install ".[video]"` for optional MP4 encoding. The UI is in Chinese.

**[Save an analysis workspace](docs/desktop.md#保存与重开分析工作区)** · In a field or replay view, press Ctrl+Shift+S to save one or both cases. Open the `.fwz` file with Ctrl+O to resume the same section, scale, step and probe histories without rerunning the solver. [Example profile](examples/terrace_profile.csv) · [Verification](docs/verification-0.20.md)

**[Review a case pair](docs/desktop.md#对比报告与复算包)** · Press F9 after pairing. Review geometry, material, loading and mesh differences and check the layer sampled at each probe. Export a standalone HTML report or a ZIP containing two editable projects and CSV tables. See the [recalculation checks](docs/verification-0.19.md).

**[Compare probe histories](docs/desktop.md#同坐标测点曲线)** · In a paired view, click the probe tool (测点) and pick a section cell. Compare replay curves at the same local coordinates, then export the plot or CSV. Gaps inside openings remain explicit. See the [numerical checks](docs/verification-0.18.md).

**[Compare two cases](docs/desktop.md#工况对比)** · Open result A, press F8 to choose B, then press F8 to switch between them. Keep the camera, section, step and color limits aligned while comparing slope safety factors or final roadway closure. See the [FLAC3D checks](docs/verification-0.17.md).

**[Section bookmarks](docs/desktop.md#保存和恢复剖切视角)** · Use Ctrl+B during a section cut to save the camera, plane position and retained side. Reopen a result or switch to a case with matching local bounds, then recall the bookmark. Cell IDs and readings come from the active case. Clear the checkbox to save only the camera.

**[3D section cuts](docs/desktop.md#三维剖切)** · Press F7 on a newly calculated result or replay. Slide the plane along X, Y or Z, choose which side to retain and align the camera with the cut. Pick a face to inspect its source cell. The current implementation supports two rows of extruded bricks. Zone fields use the retained cell and nodal motion is interpolated along intersected edges. [Check X/Z cuts](examples/verify_planes.py) or [check Y cuts](examples/verify_cuts.py).

**Dense mesh navigation** · Keep mesh edges visible when rotating or panning sections and 3D views. Dense meshes share a pixel buffer for display and face picking. Set the edge color independently of the background grid. [Benchmark and verification](docs/verification-0.13.md).

**Layer explorer** · Pick a layer in the object tree, section or 3D geometry. Click its color swatch to toggle visibility. With the layer selected in the tree, press I to isolate it, F to frame it and A to show all layers. The solver always receives the complete model.

**Two-direction mesh study** · Cross three horizontal grids with three layer row counts. Explore all nine grids in the desktop matrix, or run `python examples/verify_joint.py` to check [45 solver results](examples/joint_grid.csv) offline. Press Ctrl+B to save a section or 3D camera locally and restore it from the View menu across fields.

**[Sensitivity and mesh study](docs/study.md)** · Press F6 for three mesh levels crossed with symmetric material perturbations. The desktop tool checks each strength reduction bracket, ranks dimensionless sensitivities and reports unresolved comparisons. Run `python examples/verify_study.py` to recalculate the comparisons from the [published numerical results](examples/mesh_sensitivity.csv) without a solver.

**[Layered models and mesh comparisons](docs/strata.md)** · Sketch boundaries or import multiple DXF lines, reuse a local material library and inspect per-zone assignments. Try the weathered slope, dipping weak seam and layered roadway. Run `python examples/layer_inputs.py layer-demo` to create editable examples and a DXF exercise. Results are teaching benchmarks only.

[Solver interface](docs/architecture.md) · Only FLAC3D is connected. Use `--solver flac3d` and `--executable` or keep your existing commands.

[中文](README.md) · [AtomGit](https://atomgit.com/wangfugui26/flac3d-workflow) · [Apache 2.0](LICENSE)

Define slope geometry and material properties in YAML, run FLAC3D 7 cases in separate folders, and compare the vertical displacement at the crest. You can reproduce the chart below with Python alone.

![Crest vertical displacement against solver cycle for a 45-degree slope](docs/crest.png)

## Reproduce the report

Use Python 3.9 or later in a virtual environment.

```sh
git clone https://github.com/Wangquanfugui26/flac3d-workflow.git
cd flac3d-workflow
python -m pip install .
flac3d-workflow report examples/crest.his -o report.html
```

Open `report.html` offline. The [bundled history](examples/crest.his) contains 68 samples. The last sample is at cycle 680, four cycles before the solver stopped. Negative displacement indicates downward motion. Cycles measure numerical iteration, not elapsed physical time.

## Run a mesh sensitivity study

You need a separately licensed FLAC3D 7 console for this step. In PowerShell, replace the path with your executable location and use a new output directory for each batch.

```powershell
$solver = "C:\Itasca\FLAC3D700\exe64\flac3d700_console.exe"
flac3d-workflow batch -t slope -p examples/refinement.yaml --flac3d-path $solver --output-dir runs/refinement --timeout 90
Import-Csv runs/refinement/summary.csv | Format-Table case,status,zones,stop_cycle,crest_z_m
```

The [configuration](examples/refinement.yaml) scales each mesh dimension while keeping the 30 m slope height, 45° angle and crest monitoring point fixed. The model uses gravity loading, a Mohr–Coulomb material, a fixed base and normal restraints on the side faces.

| Mesh scale | Zones | Stop cycle | Vertical displacement at stop (mm) |
| ---: | ---: | ---: | ---: |
| 1 | 192 | 684 | −157.805 |
| 2 | 1,536 | 1,798 | −147.285 |
| 3 | 5,184 | 3,165 | −142.369 |

These reference runs used FLAC3D 7.0 on Windows. All reached the target average force ratio of 1e-5. Displacement magnitude still changed by 3.34% between the two finest meshes, so mesh independence remains unverified.

Inspect each case's `solver.log` before interpreting results. A `cycle_limit` row means the iteration budget ran out. The batch retains such rows and returns a nonzero exit code. The parser expects English console output from the generated slope scripts.

## Native strength reduction

With the same console path, choose a new directory and run the 45° teaching case.

```powershell
flac3d-workflow fos -c examples/slope_config.yaml --flac3d-path $solver --output-dir runs/fos45 --resolution 0.01 --timeout 600
```

The command checks gravity equilibrium before invoking FLAC3D strength reduction. It restores both bounding states and reads their factors from FISH. Inspect `fos.json`, `gravity/solver.log`, `solver.log` and the three `sr-*.sav` files. The example returns approximately 2.46 with stable and unstable bounds of 2.45313 and 2.46094. The search interval is a numerical tolerance. The timeout applies separately to each stage. Failed checks produce a nonzero exit code and no new result.

**Scope** — This homogeneous teaching model has no field calibration or verified mesh independence. Do not use the example to establish site safety. Tunnel, excavation and triaxial templates remain experimental. Run trusted scripts only, in a dedicated console process.

## Inspect the 3D fields

```powershell
flac3d-workflow fields runs/fos45 --flac3d-path $solver --state unstable --output-dir runs/upper
```

Open model.html in a WebGL browser to rotate the surface, switch fields or isolate the candidate band. The export includes a central section, node and zone CSV files and a JSON summary. To reproduce the 1,536-zone figure below, run `fos` with [fields.yaml](examples/fields.yaml) first. Use fresh directories for each run.

![Midplane at the unstable bound](docs/slope-fields.png)

The screening algorithm selects the largest face-connected group of shear-yielding zones (current or past) with positive shear strain increment at or above the 85th percentile. Adjust `--percentile` to test sensitivity. This example touches the right boundary at P85 but not at P90. A candidate group does not establish a failure surface.

## Test the workflow

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q -rs
```

To include the five live console tests, set `$env:FLAC3D_CONSOLE = $solver` before running pytest. For bug reports, include the software versions, a minimal anonymized YAML file and the relevant log excerpt.
