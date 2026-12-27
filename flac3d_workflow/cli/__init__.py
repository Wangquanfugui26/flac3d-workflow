"""Command-line interface for flac3d-workflow."""

import argparse
import sys
from pathlib import Path


def main() -> None:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="flac3d-workflow",
        description="FLAC3D automated workflow framework — parametric modeling, batch solving, "
                    "result extraction, and reporting for geotechnical engineering",
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.3.0")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # generate command
    gen_parser = subparsers.add_parser("generate", help="Generate parametric FLAC3D model script")
    gen_parser.add_argument("template", choices=["slope", "tunnel", "foundation_pit", "triaxial"],
                          help="Model template type")
    gen_parser.add_argument("--config", "-c", type=str, help="YAML configuration file")
    gen_parser.add_argument("--output", "-o", type=str, default="model.dat", help="Output script path")
    gen_parser.add_argument("--params", type=str, help="Parameter overrides (JSON string)")

    # solve command
    solve_parser = subparsers.add_parser("solve", help="Execute FLAC3D simulation")
    solve_parser.add_argument("script", type=str, help="FLAC3D script file")
    solve_parser.add_argument("--flac3d-path", type=str, default="flac3d.exe",
                          help="Path to FLAC3D executable")
    solve_parser.add_argument("--output-dir", type=str, default=".", help="Output directory")

    # batch command
    batch_parser = subparsers.add_parser("batch", help="Batch solve multiple parameter sets")
    batch_parser.add_argument("--params", "-p", type=str, required=True,
                          help="Parameter grid YAML file")
    batch_parser.add_argument("--template", "-t", type=str, required=True,
                          help="Model template")
    batch_parser.add_argument("--output-dir", type=str, default="batch_results",
                          help="Output directory")
    batch_parser.add_argument("--flac3d-path", type=str, default="flac3d.exe",
                          help="Path to FLAC3D executable")

    fos = subparsers.add_parser("fos", help="Native FLAC3D 7 slope strength reduction")
    fos.add_argument("-c", "--config", required=True)
    fos.add_argument("--output-dir", required=True, help="New directory for this case")
    fos.add_argument("--flac3d-path", required=True, help="FLAC3D 7 console executable")
    fos.add_argument("--resolution", type=float, default=0.01)
    fos.add_argument("--timeout", type=int, default=600, help="Seconds per stage")

    fields = subparsers.add_parser("fields", help="Visualize a native slope FoS save")
    fields.add_argument("case", help="Directory produced by fos")
    fields.add_argument("--flac3d-path", required=True)
    fields.add_argument("--output-dir", required=True)
    fields.add_argument("--state", choices=["stable", "unstable"], default="unstable")
    fields.add_argument("--percentile", type=float, default=85)
    fields.add_argument("--timeout", type=int, default=120)

    # report command
    report_parser = subparsers.add_parser("report", help="Generate analysis report from results")
    report_parser.add_argument("results", type=str, help="Crest .his or CSV file")
    report_parser.add_argument("--output", "-o", type=str, default="report.html",
                          help="Output report path")
    report_parser.add_argument("--format", type=str, default="html", choices=["html", "markdown"],
                          help="Report format")

    for command in (solve_parser, batch_parser):
        command.add_argument("--timeout", type=int, default=3600, help="Seconds per case")
    args = parser.parse_args()
    if getattr(args, "timeout", 1) <= 0:
        parser.error("--timeout must be positive")

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "fields":
        from ..fields import export_case
        try:
            result = export_case(args.case, args.output_dir, args.flac3d_path, args.state,
                                 args.percentile, args.timeout)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
            sys.exit(f"Field export failed: {exc}")
        print(f"{args.state}: {result['zones']} zones, {result['candidate_zones']} candidates")
        if result["boundary_contact"]:
            print("Check boundary contact: " + ", ".join(result["boundary_contact"]))
        print(Path(args.output_dir) / "model.html")
    elif args.command == "fos":
        import yaml
        from ..fos import run_fos
        try:
            params = yaml.safe_load(Path(args.config).read_bytes())
            result = run_fos(params, args.output_dir, args.flac3d_path,
                             args.resolution, args.timeout)
        except (ValueError, RuntimeError, OSError, yaml.YAMLError) as exc:
            sys.exit(f"FOS failed: {exc}")
        print(f"FoS {result['factor_of_safety']:.6g} | stable {result['stable']:.6g}"
              f" | unstable {result['unstable']:.6g} | {args.output_dir}/fos.json")
    elif args.command == "generate":
        _cmd_generate(args)
    elif args.command == "solve":
        _cmd_solve(args)
    elif args.command == "batch":
        _cmd_batch(args)
    elif args.command == "report":
        _cmd_report(args)


def _cmd_generate(args: argparse.Namespace) -> None:
    """Handle generate command."""
    from ..core import ModelGenerator
    import json

    generator = ModelGenerator(template=args.template)

    # Load config from YAML if provided
    if args.config:
        import yaml
        config_path = Path(args.config)
        if not config_path.exists():
            print(f"Error: Config file not found: {args.config}", file=sys.stderr)
            sys.exit(1)
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        generator.set_params(**config)

    # Override with JSON params if provided
    if args.params:
        try:
            params = json.loads(args.params)
            generator.set_params(**params)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON params: {e}", file=sys.stderr)
            sys.exit(1)

    script = generator.generate()
    script.save(args.output)
    print(f"OK: Generated {args.template} model: {args.output}")


def _cmd_solve(args: argparse.Namespace) -> None:
    """Handle solve command."""
    from ..runner import FLAC3DRunner, SolverConfig

    config = SolverConfig(flac3d_path=args.flac3d_path, timeout_seconds=args.timeout)
    runner = FLAC3DRunner(config)
    result = runner.run_script(args.script, args.output_dir)

    if result.success:
        print(f"OK: {result.status} in {result.duration_seconds:.1f}s")
        print(f"  Output: {result.output_dir}")
    else:
        print(f"ERROR: Solve failed: {result.error_message}", file=sys.stderr)
        sys.exit(1)


def _cmd_batch(args: argparse.Namespace) -> None:
    """Handle batch command."""
    from ..core import ParamManager, ModelGenerator
    from ..runner import BatchSolver

    # Load parameter grid
    param_path = Path(args.params)
    if not param_path.exists():
        print(f"Error: Parameter file not found: {args.params}", file=sys.stderr)
        sys.exit(1)

    pm = ParamManager.from_yaml(args.params)
    if not len(pm):
        sys.exit("Empty parameter grid")
    root = Path(args.output_dir)
    if root.exists() and (any(root.glob("model_*")) or (root / "summary.csv").exists()):
        sys.exit("Existing batch files found. Choose a new --output-dir.")
    print(f"Loaded {pm.total_combinations} parameter combinations")

    # Generate models and add to batch
    solver = BatchSolver(flac3d_path=args.flac3d_path)

    solver.config.timeout_seconds = args.timeout
    for idx, param_set in enumerate(pm):
        generator = ModelGenerator(template=args.template)
        generator.set_params(**param_set.params)
        script = generator.generate()

        script_path = Path(args.output_dir) / f"model_{idx:03d}.dat"
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script.save(str(script_path))

        solver.add_model(str(script_path), param_set.params)

    print(f"Running {len(pm)} models...")
    solver.run(args.output_dir)

    # Print summary
    summary = solver.summary()
    print(f"\n{'='*50}")
    print(f"Batch Summary: {root / 'summary.csv'}")
    print(f"  Total: {summary['total']}")
    print(f"  Success: {summary['success']}")
    print(f"  Failure: {summary['failure']}")
    print(f"  Duration: {summary['total_duration']:.1f}s")
    print(f"{'='*50}")
    if summary["failure"]:
        sys.exit(1)


def _cmd_report(args: argparse.Namespace) -> None:
    """Handle report command."""
    from .report import write_report
    write_report(Path(args.results), Path(args.output), args.format)
    print(f"Report generated: {args.output}")


if __name__ == "__main__":
    main()