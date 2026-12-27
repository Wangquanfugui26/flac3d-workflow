"""FISH script generation and encapsulation for FLAC3D."""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class FishFunction:
    """A single FISH function definition."""
    name: str
    body: list[str]
    local_vars: list[str] = field(default_factory=list)

    def to_string(self) -> str:
        """Generate FISH function definition string."""
        lines = [f"def {self.name}"]
        if self.local_vars:
            lines.append(f"  {'; '.join(self.local_vars)}")
        for line in self.body:
            lines.append(f"  {line}")
        lines.append("end")
        return "\n".join(lines)


@dataclass
class FishScript:
    """FLAC3D FISH script container with generation capabilities."""
    header: list[str] = field(default_factory=list)
    functions: list[FishFunction] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    footer: list[str] = field(default_factory=list)

    def add_header(self, line: str) -> "FishScript":
        self.header.append(line)
        return self

    def add_function(self, func: FishFunction) -> "FishScript":
        self.functions.append(func)
        return self

    def add_command(self, cmd: str) -> "FishScript":
        self.commands.append(cmd)
        return self

    def add_footer(self, line: str) -> "FishScript":
        self.footer.append(line)
        return self

    def to_string(self) -> str:
        """Generate complete FISH script string."""
        parts = []
        if self.header:
            parts.append("; " + "\n; ".join(self.header))
            parts.append("")
        for func in self.functions:
            parts.append(func.to_string())
            parts.append("")
        if self.commands:
            parts.extend(self.commands)
            parts.append("")
        if self.footer:
            parts.extend(self.footer)
        return "\n".join(parts)

    def save(self, filepath: str) -> None:
        """Save script to file."""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.to_string())


class FishBuilder:
    """Fluent builder for constructing FISH scripts."""

    def __init__(self) -> None:
        self._script = FishScript()

    def title(self, name: str) -> "FishBuilder":
        self._script.add_header(f"Project: {name}")
        return self

    def author(self, name: str) -> "FishBuilder":
        self._script.add_header(f"Author: {name}")
        return self

    def description(self, desc: str) -> "FishBuilder":
        self._script.add_header(f"Description: {desc}")
        return self

    def add_function(self, name: str, body: list, local_vars: Optional[list] = None) -> "FishBuilder":
        func = FishFunction(name=name, body=body, local_vars=local_vars or [])
        self._script.add_function(func)
        return self

    def add_command(self, cmd: str) -> "FishBuilder":
        self._script.add_command(cmd)
        return self

    def add_footer(self, line: str) -> "FishBuilder":
        self._script.add_footer(line)
        return self

    def build(self) -> FishScript:
        return self._script


def fish_set_param(name: str, value: Any) -> str:
    """Generate FISH command to set a parameter."""
    if isinstance(value, str):
        return f"fish set '{name}' = '{value}'"
    elif isinstance(value, bool):
        return f"fish set {name} = {str(value).lower()}"
    else:
        return f"fish set {name} = {value}"


def fish_call(name: str, *args: Any) -> str:
    """Generate FISH function call command."""
    args_str = ", ".join(str(a) for a in args)
    return f"fish call {name}({args_str})" if args_str else f"fish call {name}"


def fish_history_add(name: str, expression: str, interval: int = 1) -> str:
    """Generate FISH history tracking command."""
    lines = [
        f"fish history add {name}",
        f"  {expression}",
        f"  range interval {interval}",
    ]
    return "\n".join(lines)
