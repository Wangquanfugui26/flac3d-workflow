"""Solver-independent inputs and results, with lazy legacy exports."""
from .result import SolverResult
from .slope import SlopeSpec
from .param_manager import ParamManager, ParamSet

__all__ = ["SlopeSpec", "SolverResult", "ParamManager", "ParamSet",
           "ModelGenerator", "FishScript", "FishFunction", "FishBuilder"]


def __getattr__(name):
    if name == "ModelGenerator":
        from .model_generator import ModelGenerator
        return ModelGenerator
    if name in {"FishScript", "FishFunction", "FishBuilder"}:
        from . import fish_script
        return getattr(fish_script, name)
    raise AttributeError(name)
