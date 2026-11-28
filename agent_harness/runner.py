from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .core import TaskResult
from .routing import RoutingDecision


@dataclass(frozen=True)
class BenchmarkTask:
    id: str
    prompt: str
    checks: tuple[dict[str, Any], ...] = ()
    tools: tuple[str, ...] = ("bash", "read", "write", "edit", "list")
    max_turns: int = 8
    skills: tuple[str, ...] = ()
    difficulty: str = ""
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "BenchmarkTask":
        if not isinstance(value, dict):
            raise ValueError("task must be an object")
        task_id = value.get("id") or value.get("task_id")
        prompt = value.get("prompt") or value.get("instruction")
        if not task_id or not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("task requires id and prompt")
        checks = value.get("checks", ()) or ()
        tools = value.get("tools", ("bash", "read", "write", "edit", "list")) or ()
        skills = value.get("skills", ()) or ()
        if not isinstance(checks, (list, tuple)) or not all(
            isinstance(check, dict) for check in checks
        ):
            raise ValueError("checks must be an array of objects")
        if not isinstance(tools, (list, tuple)) or isinstance(tools, str) or not all(
            isinstance(tool, str) for tool in tools
        ):
            raise ValueError("tools must be an array of strings")
        if not isinstance(skills, (list, tuple)) or isinstance(skills, str) or not all(
            isinstance(skill, str) for skill in skills
        ):
            raise ValueError("skills must be an array of strings")
        try:
            max_turns = int(value.get("max_turns", 8))
        except (TypeError, ValueError) as exc:
            raise ValueError("max_turns must be a positive integer") from exc
        if max_turns < 1:
            raise ValueError("max_turns must be a positive integer")
        metadata = value.get("metadata", {}) or {}
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be an object")
        return cls(
            id=str(task_id),
            prompt=prompt,
            checks=tuple(dict(check) for check in checks),
            tools=tuple(tools),
            max_turns=max_turns,
            skills=tuple(skills),
            difficulty=str(value.get("difficulty", "")),
            source=str(value.get("source", "")),
            metadata=dict(metadata),
        )


@dataclass
class BenchmarkRun:
    schema_version: int
    suite_id: str
    model: str
    runner: str
    started_at: str
    finished_at: str
    duration_seconds: float
    results: list[TaskResult]
    routing: list[RoutingDecision] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "suite_id": self.suite_id,
            "model": self.model,
            "runner": self.runner,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "results": [result.to_dict() for result in self.results],
            "routing": [decision.to_dict() for decision in self.routing],
            "metadata": self.metadata,
        }

    def summary(self) -> dict[str, Any]:
        total = len(self.results)
        passed = sum(result.success for result in self.results)
        completed = sum(result.completed for result in self.results)
        return {
            "tasks": total,
            "passed": passed,
            "success_rate": passed / total if total else 0.0,
            "completed": completed,
            "completion_rate": completed / total if total else 0.0,
            "checks_passed": sum(result.checks_passed for result in self.results),
            "checks_total": sum(result.checks_total for result in self.results),
            "turns": sum(result.turns for result in self.results),
            "duration_seconds": self.duration_seconds,
        }


HarnessFactory = Callable[[BenchmarkTask], Any]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _git_metadata(repo_root: str | os.PathLike[str] | None) -> dict[str, Any]:
    root = Path(repo_root).resolve() if repo_root else Path.cwd()
    if not (root / ".git").exists() and not (root / ".git").is_file():
        return {"revision": None, "branch": None, "dirty": None}
    commands = {
        "revision": ["git", "rev-parse", "HEAD"],
        "branch": ["git", "branch", "--show-current"],
        "status": ["git", "status", "--porcelain=v1"],
    }
    values: dict[str, Any] = {}
    for key, command in commands.items():
        result = subprocess.run(command, cwd=root, text=True, capture_output=True, check=False, stdin=subprocess.DEVNULL)
        values[key] = result.stdout.strip() if result.returncode == 0 else None
    values["dirty"] = bool(values["status"]) if values["status"] is not None else None
    values.pop("status", None)
    return values


def _is_task_payload(value: Any) -> bool:
    return isinstance(value, dict) and bool(
        (value.get("id") or value.get("task_id"))
        and (value.get("prompt") or value.get("instruction"))
    )


def _is_result_payload(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    return any(
        key in value
        for key in ("results", "suite_id", "summary", "schema_version")
    ) and not any(key in value for key in ("tasks", "prompt", "instruction"))


def load_tasks(path: str | os.PathLike[str]) -> list[BenchmarkTask]:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(path)
    files = (
        sorted([*source.glob("*.json"), *source.glob("*.jsonl")])
        if source.is_dir()
        else [source]
    )
    tasks: list[BenchmarkTask] = []
    for file_path in files:
        if file_path.suffix == ".jsonl":
            rows = [
                json.loads(line)
                for line in file_path.read_text(errors="replace").splitlines()
                if line.strip()
            ]
            if source.is_dir() and rows and not any(_is_task_payload(row) for row in rows):
                continue
        else:
            payload = json.loads(file_path.read_text(errors="replace"))
            if source.is_dir() and _is_result_payload(payload):
                continue
            rows = payload.get("tasks", payload) if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError(f"task file must contain an array: {file_path}")
        task_rows = [row for row in rows if _is_task_payload(row)]
        if source.is_dir() and not task_rows:
            continue
        if not source.is_dir() and len(task_rows) != len(rows):
            raise ValueError(f"task file contains a non-task row: {file_path}")
        tasks.extend(BenchmarkTask.from_dict(row) for row in task_rows)
    if not tasks:
        raise ValueError(f"no tasks found in {path}")
    return tasks


def _safe_component(value: str, field: str) -> str:
    if not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise ValueError(f"{field} must be a single path component")
    return value


def _is_within_sandbox(root: Path, path: Path) -> bool:
    return path == root or root in path.parents


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


class BenchmarkRunner:
    def __init__(
        self,
        harness_factory: HarnessFactory,
        *,
        output_dir: str | os.PathLike[str] | None = None,
        repo_root: str | os.PathLike[str] | None = None,
        task_env_dir: str | os.PathLike[str] | None = None,
    ) -> None:
        self.harness_factory = harness_factory
        self.output_dir = Path(output_dir) if output_dir else None
        self.repo_root = Path(repo_root).resolve() if repo_root else None
        self.task_env_dir = Path(task_env_dir) if task_env_dir else None

    def _task_env_path(self, task: BenchmarkTask) -> Path | None:
        if self.task_env_dir is None:
            return None
        # Sanitize the task id so it can never escape task_env_dir.
        safe_id = _safe_component(task.id, "task id")
        base = self.task_env_dir / safe_id
        candidates = [
            base / "environment",
            base,
        ]
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
        return base / "environment"

    def _import_task_env(self, sandbox: Any, source: Path | None) -> Path:
        """Materialize a task environment inside sandbox.root.

        `Sandbox.set_task_root` requires the task root to stay inside the
        sandbox root, so a task environment living outside is copied in.
        """
        root = Path(sandbox.root).resolve()
        target = root / "task_env"
        src: Path | None = None
        if source is not None:
            try:
                src = Path(source).resolve()
            except OSError:
                src = None
            if src is not None and not src.exists():
                src = None
        # Source already inside the sandbox root: use it in place.
        if src is not None and _is_within_sandbox(root, src):
            return src
        if src is not None:
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            if src.is_dir():
                shutil.copytree(src, target)
            else:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, target / src.name)
            return target
        # No usable source: provide an empty task root inside the sandbox.
        target.mkdir(parents=True, exist_ok=True)
        return target

    def run_task(self, task: BenchmarkTask) -> TaskResult:
        harness = self.harness_factory(task)
        task_env = self._task_env_path(task)
        if task_env is not None and hasattr(harness, "sandbox"):
            sandbox = harness.sandbox
            sandbox.set_task_root(self._import_task_env(sandbox, task_env))
        return harness.run(
            task.prompt,
            task_id=task.id,
            checks=list(task.checks),
            tools=list(task.tools),
            max_turns=task.max_turns,
        )

    def run_suite(
        self,
        tasks: Iterable[BenchmarkTask],
        *,
        suite_id: str,
        model: str,
        runner: str = "agent-harness",
        routing: Iterable[RoutingDecision] = (),
        metadata: dict[str, Any] | None = None,
    ) -> BenchmarkRun:
        task_list = list(tasks)
        started = datetime.now(timezone.utc)
        results: list[TaskResult] = []
        for task in task_list:
            task_started = datetime.now(timezone.utc)
            try:
                results.append(self.run_task(task))
            except Exception as exc:
                finished = datetime.now(timezone.utc)
                results.append(
                    TaskResult(
                        task_id=task.id,
                        model=model,
                        runner=runner,
                        prompt=task.prompt,
                        success=False,
                        completed=False,
                        error=f"{type(exc).__name__}: {exc}",
                        started_at=task_started.isoformat(),
                        finished_at=finished.isoformat(),
                        duration_seconds=(finished - task_started).total_seconds(),
                        checks=list(task.checks),
                        metadata={"task": task.metadata},
                    )
                )
        finished = datetime.now(timezone.utc)
        run = BenchmarkRun(
            schema_version=1,
            suite_id=_safe_component(suite_id, "suite_id"),
            model=_safe_component(model, "model"),
            runner=runner,
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            duration_seconds=(finished - started).total_seconds(),
            results=results,
            routing=list(routing),
            metadata={
                "source": _git_metadata(self.repo_root),
                "tasks": [task.metadata for task in task_list],
                "user": dict(metadata or {}),
            },
        )
        if self.output_dir:
            self.write_run(run)
        return run

    def write_run(self, run: BenchmarkRun) -> Path:
        if self.output_dir is None:
            raise ValueError("output_dir is required to write a run")
        suite_id = _safe_component(run.suite_id, "suite_id")
        model = _safe_component(run.model, "model")
        path = self.output_dir / f"{suite_id}_{model}_{run.started_at[:19].replace(':', '-')}.json"
        _atomic_write_json(path, run.to_dict())
        return path


def format_run_summary(run: BenchmarkRun) -> str:
    summary = run.summary()
    return (
        f"{summary['passed']}/{summary['tasks']} passed "
        f"({summary['success_rate']:.1%}); "
        f"{summary['completed']}/{summary['tasks']} completed "
        f"({summary['completion_rate']:.1%})"
    )


__all__ = [
    "BenchmarkRun",
    "BenchmarkRunner",
    "BenchmarkTask",
    "format_run_summary",
    "load_tasks",
]
