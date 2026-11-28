from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import ToolResult


_BLOCKED_COMMANDS = (
    r"\b(?:sudo|su)\b",
    r"\b(?:mount|umount|mkfs|fdisk|parted)\b",
    r"\bdd\s+if=",
    r"\brm\s+[^\n]*(?:-r|-rf|--recursive)\b",
    r"\b(?:kill|pkill)\s+",
    r"\bchmod\s+777\b",
)
_NETWORK_COMMANDS = (
    r"\b(?:curl|wget|ssh|scp|nc|ncat|nmap|telnet|socat)\b",
)
_REQUIRED_ARGUMENTS = {
    "bash": (("command",),),
    "read": (("filePath", "path"),),
    "write": (("filePath", "path"), ("content",)),
    "edit": (("filePath", "path"),),
    "list": (),
    "search": (("pattern",),),
}


def _missing_required(
    arguments: dict[str, Any], requirements: tuple[tuple[str, ...], ...]
) -> str | None:
    for group in requirements:
        if not any(arguments.get(key) not in (None, "") for key in group):
            return ", ".join(group)
    return None


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "detail": self.detail}


class Sandbox:
    def __init__(
        self,
        root: str | os.PathLike[str],
        timeout: float = 120.0,
        max_output_chars: int = 8000,
        allow_network: bool = False,
        isolation: str = "auto",
        *,
        task_root: str | os.PathLike[str] | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if max_output_chars < 1:
            raise ValueError("max_output_chars must be positive")
        if isolation not in {"auto", "bwrap", "none"}:
            raise ValueError("isolation must be auto, bwrap, or none")
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.max_output_chars = max_output_chars
        self.allow_network = allow_network
        self.isolation = isolation
        self._bwrap = shutil.which("bwrap") if isolation in {"auto", "bwrap"} else None
        self._bwrap_available = self._bwrap is not None and self._probe_bwrap()
        self._app_root = Path(task_root).resolve() if task_root else None

    def set_task_root(self, path: str | os.PathLike[str]) -> None:
        resolved = Path(path).resolve()
        self._app_root = resolved
        if resolved.exists() and (resolved / "app").is_dir():
            self._app_root = resolved / "app"

    def _probe_bwrap(self) -> bool:
        if not self._bwrap:
            return False
        try:
            result = subprocess.run(
                [self._bwrap, "--ro-bind", "/", "/", "--", "true"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _aliases(self) -> dict[str, Path]:
        aliases = {"/workspace": self.root}
        if self._app_root is not None:
            aliases["/app"] = self._app_root
        return aliases

    def _path(self, value: str | os.PathLike[str], *, must_exist: bool = False) -> Path:
        candidate = Path(value)
        if candidate.is_absolute():
            raw = str(candidate)
            aliases = self._aliases()
            for prefix, target in aliases.items():
                if raw == prefix or raw.startswith(prefix + "/"):
                    resolved = (target / raw[len(prefix):].lstrip("/")).resolve()
                    if target not in resolved.parents and resolved != target:
                        if not any(
                            t == resolved or t in resolved.parents
                            for t in aliases.values()
                        ):
                            raise ValueError(f"path escapes sandbox: {value}")
                    if must_exist and not resolved.exists():
                        raise FileNotFoundError(str(value))
                    return resolved
            if "/app" in raw.split("/", 2)[:2]:
                resolved = candidate.resolve()
                if must_exist and not resolved.exists():
                    raise FileNotFoundError(str(value))
                return resolved
        resolved = candidate.resolve() if candidate.is_absolute() else (self.root / candidate).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise ValueError(f"path escapes sandbox: {value}")
        if must_exist and not resolved.exists():
            raise FileNotFoundError(str(value))
        return resolved


    @staticmethod
    def _blocked(command: str, allow_network: bool) -> str | None:
        lowered = command.lower()
        for pattern in _BLOCKED_COMMANDS:
            if re.search(pattern, lowered, re.IGNORECASE):
                return pattern
        if not allow_network:
            for pattern in _NETWORK_COMMANDS:
                if re.search(pattern, lowered, re.IGNORECASE):
                    return "network command"
        return None

    def _clip(self, value: str) -> str:
        if len(value) <= self.max_output_chars:
            return value
        keep = self.max_output_chars // 2
        return value[:keep] + f"\n...[clipped {len(value) - self.max_output_chars} chars]...\n" + value[-keep:]

    def _environment(self) -> dict[str, str]:
        return {
            "HOME": str(self.root),
            "LANG": "C.UTF-8",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "TMPDIR": str(self.root / "tmp"),
            "PYTHONHASHSEED": "0",
        }

    def _use_bwrap(self) -> bool:
        return self.isolation == "bwrap" and self._bwrap_available

    def _bwrap_command(self, command: list[str]) -> list[str]:
        if not self._bwrap_available:
            raise RuntimeError("bwrap is unavailable in this environment")
        root = str(self.root)
        app_source = str(self._app_root) if self._app_root else "/tmp/app"
        binds = [
            ("--ro-bind", "/usr", "/usr"),
            ("--ro-bind", "/bin", "/bin"),
            ("--ro-bind", "/lib", "/lib"),
        ]
        if Path("/lib64").exists():
            binds.append(("--ro-bind", "/lib64", "/lib64"))
        if Path("/etc").exists():
            binds.append(("--ro-bind", "/etc", "/etc"))
        argv = [
            self._bwrap,
            "--die-with-parent",
            "--new-session",
            "--unshare-user",
            "--unshare-pid",
        ]
        if not self.allow_network:
            argv.append("--unshare-net")
        argv.extend(
            [
                "--bind",
                app_source,
                "/app",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--tmpfs",
                "/tmp",
                "--bind",
                root,
                "/workspace",
                "--chdir",
                "/workspace",
                "--setenv",
                "HOME",
                "/workspace",
                "--setenv",
                "PATH",
                "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            ]
        )
        for bind in binds:
            argv.extend(bind)
        argv.extend(["--", *command])
        return argv

    def _run(self, command: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        argv = self._bwrap_command(command) if self._use_bwrap() else command
        process_env = self._environment()
        if env:
            process_env.update(env)
        try:
            return subprocess.run(
                argv,
                cwd=self.root,
                env=process_env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                start_new_session=True,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise

    def bash(self, command: str) -> ToolResult:
        command = str(command).strip()
        if not command:
            return ToolResult("bash", "", error="empty command")
        reason = self._blocked(command, self.allow_network)
        if reason:
            return ToolResult("bash", "", error=f"blocked command: {reason}")
        try:
            completed = self._run(["bash", "-lc", command])
        except FileNotFoundError as exc:
            return ToolResult("bash", "", error=f"command unavailable: {exc}")
        except RuntimeError as exc:
            return ToolResult("bash", "", error=str(exc))
        except subprocess.TimeoutExpired as exc:
            output = self._clip(str(exc.stdout or "") + str(exc.stderr or ""))
            return ToolResult("bash", output, error="command timed out", returncode=None)
        output = self._clip(str(completed.stdout or "") + str(completed.stderr or ""))
        return ToolResult("bash", output, returncode=completed.returncode)

    def read(self, path: str | os.PathLike[str]) -> ToolResult:
        try:
            resolved = self._path(path, must_exist=True)
            if not resolved.is_file():
                return ToolResult("read", "", error=f"not a file: {path}")
            return ToolResult("read", self._clip(resolved.read_text(errors="replace")))
        except Exception as exc:
            return ToolResult("read", "", error=str(exc))

    def write(self, path: str | os.PathLike[str], content: str) -> ToolResult:
        try:
            resolved = self._path(path)
            resolved.parent.mkdir(parents=True, exist_ok=True)
            resolved.write_text(str(content))
            return ToolResult("write", f"wrote {len(str(content))} bytes to {path}")
        except Exception as exc:
            return ToolResult("write", "", error=str(exc))

    def edit(self, path: str | os.PathLike[str], old: str, new: str) -> ToolResult:
        try:
            resolved = self._path(path, must_exist=True)
            text = resolved.read_text(errors="replace")
            if old and old not in text:
                return ToolResult("edit", "", error="old text not found")
            resolved.write_text(text.replace(old, new, 1) if old else text + new)
            return ToolResult("edit", f"edited {path}")
        except Exception as exc:
            return ToolResult("edit", "", error=str(exc))

    def list(self, path: str | os.PathLike[str] = ".") -> ToolResult:
        try:
            resolved = self._path(path, must_exist=True)
            if not resolved.is_dir():
                return ToolResult("list", "", error=f"not a directory: {path}")
            lines = [str(item.relative_to(self.root)) for item in sorted(resolved.iterdir())]
            return ToolResult("list", "\n".join(lines))
        except Exception as exc:
            return ToolResult("list", "", error=str(exc))

    def search(self, pattern: str, path: str | os.PathLike[str] = ".") -> ToolResult:
        try:
            root = self._path(path, must_exist=True)
            if not root.is_dir():
                return ToolResult("search", "", error=f"not a directory: {path}")
            matches = [str(item.relative_to(self.root)) for item in root.rglob("*") if re.search(pattern, item.name)]
            return ToolResult("search", "\n".join(matches))
        except Exception as exc:
            return ToolResult("search", "", error=str(exc))

    def execute(self, name: str, arguments: dict[str, Any] | None) -> ToolResult:
        args = arguments or {}
        aliases = {"terminal": "bash", "command": "bash", "read_file": "read", "write_file": "write", "search_files": "search"}
        tool = aliases.get(name, name)
        try:
            required = _REQUIRED_ARGUMENTS.get(tool)
            if required:
                missing = _missing_required(args, required)
                if missing:
                    return ToolResult(tool, "", error=f"missing required argument: {missing}")
            if tool == "bash":
                return self.bash(str(args.get("command", "")))
            if tool == "read":
                return self.read(args.get("filePath", args.get("path", "")))
            if tool == "write":
                return self.write(args.get("filePath", args.get("path", "")), args.get("content", ""))
            if tool == "edit":
                return self.edit(args.get("filePath", args.get("path", "")), args.get("oldText", args.get("oldString", "")), args.get("newText", args.get("newString", "")))
            if tool == "list":
                return self.list(args.get("path", "."))
            if tool == "search":
                return self.search(str(args.get("pattern", "")), args.get("path", "."))
        except Exception as exc:
            return ToolResult(tool, "", error=str(exc))
        return ToolResult(tool, "", error=f"unknown tool: {name}")

    def verify(self, checks: list[dict[str, Any]]) -> tuple[int, int, list[CheckResult]]:
        passed = 0
        results: list[CheckResult] = []
        for check in checks:
            kind = check.get("kind")
            try:
                if kind == "file_exists":
                    ok = self._path(check["path"], must_exist=True).is_file()
                    detail = f"file_exists {check['path']}"
                elif kind == "dir_exists":
                    ok = self._path(check["path"], must_exist=True).is_dir()
                    detail = f"dir_exists {check['path']}"
                elif kind == "file_contains":
                    path = self._path(check["path"], must_exist=True)
                    ok = path.is_file() and str(check.get("expect", "")) in path.read_text(errors="replace")
                    detail = f"file_contains {check['path']}"
                elif kind == "file_regex":
                    path = self._path(check["path"], must_exist=True)
                    ok = path.is_file() and re.search(str(check.get("pattern", "")), path.read_text(errors="replace")) is not None
                    detail = f"file_regex {check['path']}"
                elif kind == "command_exit":
                    result = self.bash(str(check["cmd"]))
                    want = int(check.get("expect_code", 0))
                    ok = result.returncode == want
                    detail = f"command_exit rc={result.returncode} (want {want})"
                elif kind == "command_output":
                    result = self.bash(str(check["cmd"]))
                    ok = str(check.get("expect", "")) in result.output
                    detail = "command_output"
                else:
                    ok = False
                    detail = f"unknown check kind: {kind}"
            except Exception as exc:
                ok = False
                detail = f"check error: {type(exc).__name__}: {exc}"
            passed += int(ok)
            results.append(CheckResult(ok, detail))
        return passed, len(checks), results
