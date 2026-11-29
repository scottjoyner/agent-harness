from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core import ToolResult


_BLOCKED_COMMANDS = (
    r"\b(?:sudo|su)\b",
    r"\b(?:mount|umount|mkfs|fdisk|parted)\b",
    r"\bdd\s+if=",
    # `-r` can be combined with other short flags in any order (-fr, -rfv,
    # -fR, ...). Match the whole flag token so those cannot slip past.
    r"\brm\s+[^\n]*(?:--recursive|-[a-z]*r[a-z]*)\b",
    # The same recursive deletion is available without `rm -r`: `find` can
    # delete its matches directly or via `-exec rm`, and `rmdir -p` removes
    # a whole chain of parent directories.
    r"\bfind\s+[^\n]*(?:-delete|-exec(?:dir)?\s+[^\n]*\brm\b)\b",
    r"\brmdir\s+[^\n]*(?:--parents|-[a-z]*p[a-z]*)\b",
    r"\b(?:kill|pkill)\s+",
    r"\bchmod\s+777\b",
)
_NETWORK_COMMANDS = (
    r"\b(?:curl|wget|ssh|scp|nc|ncat|nmap|telnet|socat|ftp|sftp|rsync)\b",
    # `git` itself is routinely used offline; only its network subcommands
    # are treated as network access.
    r"\bgit\s+(?:clone|fetch|pull|push|ls-remote)\b",
)
_REQUIRED_ARGUMENTS = {
    "bash": (("command",),),
    "read": (("filePath", "path"),),
    "write": (("filePath", "path"), ("content",)),
    "edit": (("filePath", "path"),),
    "list": (),
    "search": (("pattern",),),
}

# System locations that are safe (read-only) for sandboxed commands to reference.
_SYSTEM_READ_ONLY_ROOTS = tuple(
    Path(p) for p in ("/usr", "/bin", "/lib", "/lib64", "/sbin", "/etc", "/dev", "/proc", "/usr/local", "/opt")
)
# Alias prefixes exposed inside the sandbox (also honoured by best-effort scans).
_WORKSPACE_ALIAS = "/workspace"
_APP_ALIAS = "/app"
# Absolute-path-looking tokens in a shell command, e.g. /etc/passwd, /a/b:c, ...
_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w$])(/[^\s'\";:|&<>()`{}\\]+)")
# Shell tokens that may contain relative paths.
_SHELL_TOKEN_RE = re.compile(r"[^\s;|&<>()`'\"]+")
# Sandbox virtual /tmp used inside bwrap.
_SANDBOX_TMP = "/tmp"


def _missing_required(
    arguments: dict[str, Any], requirements: tuple[tuple[str, ...], ...]
) -> str | None:
    for group in requirements:
        if not any(arguments.get(key) not in (None, "") for key in group):
            return ", ".join(group)
    return None


def _to_text(value: Any) -> str:
    """Decode subprocess output that may be bytes, str, or None."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, bytearray):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def _as_bytes(value: Any) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, bytearray):
        return bytes(value)
    return str(value).encode("utf-8", errors="replace")


def _kill_process_group(process: subprocess.Popen[bytes]) -> None:
    """Kill the entire process group of `process`, not just the direct child."""
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                process.kill()
            except OSError:
                pass


def _is_within(path: Path, root: Path) -> bool:
    """True if `path` equals `root` or is contained by it (both absolute)."""
    return path == root or root in path.parents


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
        self._app_root: Path | None = None
        (self.root / "tmp").mkdir(parents=True, exist_ok=True)
        if task_root is not None:
            self.set_task_root(task_root)

    def _require_inside_root(self, resolved: Path, original: str | os.PathLike[str]) -> None:
        """Raise unless `resolved` (already resolved) stays inside self.root."""
        if not _is_within(resolved, self.root):
            raise ValueError(f"task root escapes sandbox root: {original}")

    def set_task_root(self, path: str | os.PathLike[str]) -> None:
        """Point the /app alias at `path`, which must stay inside self.root."""
        resolved = Path(path).resolve()
        self._require_inside_root(resolved, path)
        self._app_root = resolved
        if resolved.exists() and (resolved / "app").is_dir():
            app = (resolved / "app").resolve()
            self._require_inside_root(app, resolved / "app")
            self._app_root = app
        # The /app alias must exist on disk (also required for bwrap binds).
        self._app_root.mkdir(parents=True, exist_ok=True)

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
                stdin=subprocess.DEVNULL,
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

    def _clip(self, value: str, keep: int | None = None) -> str:
        """Truncate `value`, keeping `keep` chars at each end.

        With keep=0 no original content is retained (not the whole string!).
        """
        if keep is None:
            if len(value) <= self.max_output_chars:
                return value
            keep = self.max_output_chars // 2
        keep = max(0, int(keep))
        if keep == 0:
            head, tail = "", ""
        else:
            head = value[:keep]
            tail = value[len(value) - keep:]
        removed = len(value) - len(head) - len(tail)
        if removed <= 0:
            return value
        return head + f"\n...[clipped {removed} chars]...\n" + tail

    def _environment(self) -> dict[str, str]:
        return {
            "HOME": str(self.root),
            "LANG": "C.UTF-8",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "TMPDIR": str(self.root / "tmp"),
            "PYTHONHASHSEED": "0",
        }

    def _use_bwrap(self) -> bool:
        """Whether to run shell commands inside a bwrap sandbox.

        isolation="auto" enables bwrap whenever it is available; explicit
        isolation="bwrap" requires it; isolation="none" disables it.
        """
        if self.isolation == "none":
            return False
        if self.isolation not in {"auto", "bwrap"}:
            return False
        if self.isolation == "bwrap" and not self._bwrap_available:
            raise RuntimeError("bwrap isolation requested but bwrap is unavailable in this environment")
        return self._bwrap_available

    def _bwrap_command(self, command: list[str]) -> list[str]:
        if not self._bwrap_available:
            raise RuntimeError("bwrap is unavailable in this environment")
        root = str(self.root)
        app_source = str(self._app_root) if self._app_root is not None else root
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
                "--setenv",
                "TMPDIR",
                _SANDBOX_TMP,
            ]
        )
        for bind in binds:
            argv.extend(bind)
        argv.extend(["--", *command])
        return argv

    def _confinement_violation(self, command: str) -> str | None:
        """Best-effort shell scan keeping `bash` inside the sandbox roots.

        Blocks absolute paths outside the sandbox (+/app) that are not
        read-only system locations, `~` escapes, and `..` segments that
        resolve outside the sandbox. (A kernel-level bwrap sandbox, used
        automatically when available, is the real boundary; this is
        defense in depth.)
        """
        allowed_roots = [self.root]
        if self._app_root is not None:
            allowed_roots.append(self._app_root)
        aliases = ((_WORKSPACE_ALIAS, self.root), (_APP_ALIAS, self._app_root))
        scan_roots = allowed_roots + list(_SYSTEM_READ_ONLY_ROOTS)

        def alias_resolved(raw: str) -> str:
            for alias, target in aliases:
                if target is None:
                    continue
                if raw == alias or raw.startswith(alias + "/"):
                    return str(target) + raw[len(alias):]
            return raw

        def allowed(resolved: Path) -> bool:
            return any(_is_within(resolved, root) for root in scan_roots)

        def sandbox_only(resolved: Path) -> bool:
            return any(_is_within(resolved, root) for root in allowed_roots)

        # 1. Absolute paths anywhere in the command.
        for match in _ABSOLUTE_PATH_RE.finditer(command):
            raw = match.group(1).rstrip(",.;:!?")
            if not raw or raw == "/":
                continue
            # Unknown shell variables can't be verified statically; skip those.
            if "$" in raw:
                continue
            resolved = Path(os.path.normpath(alias_resolved(raw)))
            if resolved.is_absolute() and not allowed(resolved):
                return f"path escapes sandbox: {raw}"

        # 2. Relative tokens containing `..`, `~`, or home references.
        for match in _SHELL_TOKEN_RE.finditer(command):
            token = match.group(0).rstrip(",")
            if token.startswith("="):
                token = token[1:]
            if not token:
                continue
            # environment assignments like FOO=../x -> check the value part
            if "=" in token and not token.startswith((".", "/", "~")):
                token = token.split("=", 1)[1]
            if not token:
                continue
            if token.startswith("~"):
                if token == "~" or token.startswith("~/"):
                    base = str(self.root)
                    rest = token[1:].lstrip("/")
                    resolved = Path(os.path.normpath(os.path.join(base, rest)))
                    if not sandbox_only(resolved):
                        return f"path escapes sandbox: {token}"
                    continue
                # ~otheruser -> a real home directory outside the sandbox
                return f"path escapes sandbox: {token}"
            if token.startswith("/") or "$" in token:
                continue  # absolute paths handled above; unknown vars skipped
            # candidate relative path (may not exist); `..` must not escape
            try:
                resolved = (self.root / token).resolve()
            except (OSError, RuntimeError):
                continue
            if not sandbox_only(resolved):
                return f"path escapes sandbox: {token}"
        return None

    def _run(self, command: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        argv = self._bwrap_command(command) if self._use_bwrap() else command
        process_env = self._environment()
        if env:
            process_env.update(env)
        process = subprocess.Popen(
            argv,
            cwd=self.root,
            env=process_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            stdout_bytes, stderr_bytes = process.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired as exc:
            # Kill the entire process group, not just the direct child.
            _kill_process_group(process)
            try:
                rest_out, rest_err = process.communicate()
            except Exception:
                rest_out, rest_err = b"", b""
            # A second communicate() returns everything captured; fall back to
            # the partial output carried by TimeoutExpired if nothing new.
            partial_out = rest_out or _as_bytes(exc.output)
            partial_err = rest_err or _as_bytes(exc.stderr)
            raise subprocess.TimeoutExpired(
                argv,
                self.timeout,
                output=_to_text(partial_out),
                stderr=_to_text(partial_err),
            ) from exc
        return subprocess.CompletedProcess(
            argv,
            process.returncode,
            _to_text(stdout_bytes),
            _to_text(stderr_bytes),
        )

    def bash(self, command: str) -> ToolResult:
        command = str(command).strip()
        if not command:
            return ToolResult("bash", "", error="empty command")
        reason = self._blocked(command, self.allow_network)
        if reason:
            return ToolResult("bash", "", error=f"blocked command: {reason}")
        confinement = self._confinement_violation(command)
        if confinement:
            return ToolResult("bash", "", error=f"blocked command: {confinement}")
        try:
            completed = self._run(["bash", "-c", command])
        except FileNotFoundError as exc:
            return ToolResult("bash", "", error=f"command unavailable: {exc}")
        except RuntimeError as exc:
            return ToolResult("bash", "", error=str(exc))
        except subprocess.TimeoutExpired as exc:
            output = self._clip(_to_text(exc.stdout) + _to_text(exc.stderr))
            return ToolResult("bash", output, error="command timed out", returncode=None)
        output = self._clip(_to_text(completed.stdout) + _to_text(completed.stderr))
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
            try:
                # Inside try: a malformed check can never escape.
                kind = check.get("kind")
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
