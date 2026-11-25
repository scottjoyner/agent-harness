from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .client import OpenAICompatibleClient
from .harnesses import create_adapter
from .routing import CandidateProfile, VectorRouter, default_candidates
from .runner import BenchmarkRunner, format_run_summary, load_tasks, BenchmarkTask

_DEFAULT_ENDPOINTS = (
    "http://127.0.0.1:1234/v1",
    "http://127.0.0.1:1235/v1",
)
_ADAPTERS = (
    "minicpm5",
    "minicpm5-x1-370",
    "minicpm5-tunnel",
    "vibethinker",
    "lfm25",
    "refinedtoolcallv5",
    "openai",
    "generic",
)


def _emit_json(payload: Any) -> None:
    json.dump(payload, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def _emit(
    payload: Any, args: argparse.Namespace, *, json_by_default: bool = False
) -> None:
    if getattr(args, "json", False) or json_by_default:
        _emit_json(payload)
        return
    if isinstance(payload, dict) and "summary" in payload:
        print(payload["summary"])
        return
    print(json.dumps(payload, indent=2, sort_keys=True))


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            result.append(value)
            seen.add(value)
    return result


def _prompt(args: argparse.Namespace) -> str:
    value = getattr(args, "prompt_option", None) or getattr(args, "prompt", None)
    if not value or not str(value).strip():
        raise ValueError("prompt is required")
    return str(value)


def _tools(args: argparse.Namespace) -> list[str] | None:
    value = getattr(args, "tools", None)
    if getattr(args, "no_tools", False):
        return []
    if value is None:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _checks(args: argparse.Namespace) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    path = getattr(args, "checks_file", None)
    if path:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            payload = payload.get("checks", [])
        if not isinstance(payload, list) or not all(
            isinstance(item, dict) for item in payload
        ):
            raise ValueError("checks file must contain an array of objects")
        checks.extend(payload)
    for raw in getattr(args, "check", ()) or ():
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("each --check value must be a JSON object")
        checks.append(value)
    return checks


def _adapter_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    adapter = getattr(args, "adapter", "minicpm5")
    endpoint = getattr(args, "endpoint", None)
    model = getattr(args, "model", None)
    if adapter in {"minicpm5", "minicpm5-tunnel"}:
        endpoint = endpoint or "http://127.0.0.1:1235/v1"
        model = model or "MiniCPM5-2B"
    elif adapter == "vibethinker":
        endpoint = endpoint or "http://127.0.0.1:1234/v1"
        model = model or "VibeThinker-3B"

    kwargs: dict[str, Any] = {}
    if endpoint is not None:
        kwargs["endpoint"] = endpoint
    if model is not None:
        kwargs["model"] = model
    api_key = getattr(args, "api_key", None)
    api_key_env = getattr(args, "api_key_env", None)
    timeout = getattr(args, "timeout", None)
    if api_key is not None:
        if endpoint is None or model is None:
            raise ValueError("--api-key requires --endpoint and --model")
        kwargs["client"] = OpenAICompatibleClient(
            endpoint,
            model,
            api_key=api_key,
            timeout=180.0 if timeout is None else timeout,
            api_key_env=api_key_env or "",
        )
    elif api_key_env is not None:
        kwargs["api_key_env"] = api_key_env
    for attribute, key in (
        ("name", "name"),
        ("parser", "parser_name"),
        ("system_prompt", "system_prompt"),
        ("temperature", "temperature"),
        ("max_tokens", "max_tokens"),
        ("timeout", "timeout"),
        ("max_turns", "max_turns"),
    ):
        value = getattr(args, attribute, None)
        if value is not None and not (key == "timeout" and "client" in kwargs):
            kwargs[key] = value
    if getattr(args, "no_tools", False):
        kwargs["enable_tools"] = False
    elif getattr(args, "tools", None) is not None:
        kwargs["enable_tools"] = True
    return kwargs


def _routing_candidates(values: list[str]) -> tuple[CandidateProfile, ...]:
    builtins = default_candidates()
    if not values:
        return builtins
    by_name = {candidate.name: candidate for candidate in builtins}
    candidates: list[CandidateProfile] = []
    for value in values:
        if "=" in value:
            name, skills = value.split("=", 1)
            name = name.strip()
            parsed_skills = tuple(
                item.strip() for item in skills.split(",") if item.strip()
            )
            if not name or not parsed_skills:
                raise ValueError(
                    "custom candidates require name and at least one skill"
                )
            candidates.append(CandidateProfile(name=name, skills=parsed_skills))
            continue
        candidate = by_name.get(value.strip())
        if candidate is None:
            raise ValueError(f"unknown routing candidate: {value}")
        candidates.append(candidate)
    if not candidates:
        raise ValueError("at least one routing candidate is required")
    return tuple(candidates)


def _health(args: argparse.Namespace) -> int:
    endpoints = _unique(
        [
            *(getattr(args, "endpoint_option", None) or []),
            *(getattr(args, "endpoint", None) or []),
        ]
    ) or list(_DEFAULT_ENDPOINTS)
    results: dict[str, Any] = {}
    for endpoint in endpoints:
        client = OpenAICompatibleClient(
            endpoint,
            model=getattr(args, "model", None) or "health",
            api_key=getattr(args, "api_key", None),
            timeout=getattr(args, "timeout", 10.0),
            api_key_env=getattr(args, "api_key_env", "OPENAI_API_KEY"),
        )
        try:
            results[endpoint] = {**client.health(), "ok": True}
        except Exception as exc:
            results[endpoint] = {
                "ok": False,
                "endpoint": endpoint,
                "error": f"{type(exc).__name__}: {exc}",
            }
    payload = {
        "ok": all(value.get("ok", False) for value in results.values()),
        "endpoints": results,
    }
    _emit(payload, args, json_by_default=True)
    return 0 if payload["ok"] else 1


def _route(args: argparse.Namespace) -> int:
    candidates = _routing_candidates(getattr(args, "candidate", None) or [])
    router = VectorRouter(
        candidates,
        fallback=getattr(args, "fallback", None),
        allow_unmatched=getattr(args, "allow_unmatched", False),
    )
    required_skills = [
        item.strip()
        for value in getattr(args, "required_skill", None) or []
        for item in value.split(",")
        if item.strip()
    ]
    decision = router.route(
        _prompt(args),
        required_skills=required_skills,
        top_k=getattr(args, "top_k", 3),
    )
    _emit(decision.to_dict(), args, json_by_default=True)
    return 0


def _run(args: argparse.Namespace) -> int:
    if getattr(args, "no_tools", False) and getattr(args, "tools", None) is not None:
        raise ValueError("--tools and --no-tools cannot be used together")
    adapter = create_adapter(
        getattr(args, "adapter", "minicpm5"), **_adapter_kwargs(args)
    )
    try:
        harness = adapter.harness(
            model_name=getattr(args, "model_name", None),
            runner_name="agent-harness",
        )
        result = harness.run(
            _prompt(args),
            task_id=getattr(args, "task_id", None) or "task",
            checks=_checks(args),
            tools=_tools(args),
            max_turns=getattr(args, "max_turns", None),
            max_tokens=getattr(args, "max_tokens", None),
        )
    finally:
        close = getattr(adapter, "close", None)
        if close is not None:
            close()
    payload = result.to_dict()
    output = getattr(args, "output", None)
    if output:
        Path(output).write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    _emit(payload, args, json_by_default=True)
    return 0 if result.success else 1


class _ClosingHarness:
    def __init__(self, adapter: Any, harness: Any) -> None:
        self.adapter = adapter
        self.harness = harness

    def run(self, prompt: str, **kwargs: Any) -> Any:
        try:
            return self.harness.run(prompt, **kwargs)
        finally:
            close = getattr(self.adapter, "close", None)
            if close is not None:
                close()


def _benchmark(args: argparse.Namespace) -> int:
    tasks_path = getattr(args, "tasks_option", None) or getattr(
        args, "tasks_path", None
    )
    if not tasks_path:
        raise ValueError("a task JSON/JSONL file or directory is required")
    tasks = load_tasks(tasks_path)
    explicit_adapter = getattr(args, "adapter", "minicpm5")
    explicit_kwargs = _adapter_kwargs(args)
    router = VectorRouter(default_candidates())

    def factory(task: BenchmarkTask) -> _ClosingHarness:
        if explicit_adapter != "minicpm5" or getattr(args, "endpoint", None) or getattr(args, "model", None):
            adapter = create_adapter(explicit_adapter, **explicit_kwargs)
        else:
            decision = routing_by_id.get(task.id)
            selected = decision.selected if decision else None
            if selected is None:
                selected = default_candidates()[0]
            model = selected.model or (selected.endpoint.split("/")[-2] if selected.endpoint else "minicpm5-2b")
            adapter = create_adapter(
                "minicpm5" if selected.parser == "minicpm5" else selected.parser,
                endpoint=selected.endpoint or "http://127.0.0.1:1235/v1",
                model=model,
                parser_name=selected.parser,
            )
        harness = adapter.harness(runner_name="agent-harness")
        return _ClosingHarness(adapter, harness)

    routing = [router.route(task.prompt, required_skills=task.skills) for task in tasks]
    routing_by_id: dict[str, Any] = {}
    for task, decision in zip(tasks, routing):
        routing_by_id[task.id] = decision
    metadata = None
    if getattr(args, "metadata", None):
        metadata = json.loads(args.metadata)
        if not isinstance(metadata, dict):
            raise ValueError("--metadata must be a JSON object")
    runner = BenchmarkRunner(
        factory,
        output_dir=getattr(args, "output_dir", None),
        repo_root=getattr(args, "repo_root", None),
        task_env_dir=getattr(args, "task_env_dir", None),
    )
    run = runner.run_suite(
        tasks,
        suite_id=getattr(args, "suite_id", None) or "agent-harness",
        model=getattr(args, "model", None) or getattr(args, "adapter", "minicpm5"),
        routing=routing,
        metadata=metadata,
    )
    if getattr(args, "json", False):
        _emit_json(run.to_dict())
    else:
        print(format_run_summary(run))
        if getattr(args, "output_dir", None):
            print(f"output directory: {Path(args.output_dir)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-harness",
        description="Route, run, and benchmark OpenAI-compatible agent models.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    health = subparsers.add_parser(
        "health", help="check OpenAI-compatible model endpoints"
    )
    health.add_argument("endpoint", nargs="*", metavar="ENDPOINT")
    health.add_argument("--endpoint", dest="endpoint_option", action="append")
    health.add_argument("--model", default="health")
    health.add_argument(
        "--api-key", help="endpoint API key (prefer an environment variable)"
    )
    health.add_argument("--api-key-env", default="OPENAI_API_KEY")
    health.add_argument("--timeout", type=float, default=10.0)
    health.add_argument("--json", action="store_true")
    health.set_defaults(handler=_health)

    route = subparsers.add_parser(
        "route", help="select a routing candidate for a prompt"
    )
    route.add_argument("prompt", nargs="?", help="task prompt")
    route.add_argument("--prompt", dest="prompt_option")
    route.add_argument(
        "--candidate",
        action="append",
        default=[],
        help="built-in candidate name or name=skill,skill (repeatable)",
    )
    route.add_argument("--fallback")
    route.add_argument("--allow-unmatched", action="store_true")
    route.add_argument("--required-skill", action="append", default=[])
    route.add_argument("--top-k", type=int, default=3)
    route.add_argument("--json", action="store_true")
    route.set_defaults(handler=_route)

    run = subparsers.add_parser("run", help="run one prompt through an adapter")
    run.add_argument("prompt", nargs="?", help="task prompt")
    run.add_argument("--prompt", dest="prompt_option")
    run.add_argument("--adapter", choices=_ADAPTERS, default="minicpm5")
    run.add_argument("--endpoint", "--base-url", dest="endpoint")
    run.add_argument("--model")
    run.add_argument("--name")
    run.add_argument("--parser")
    run.add_argument("--system-prompt")
    run.add_argument(
        "--api-key", help="endpoint API key (prefer an environment variable)"
    )
    run.add_argument("--api-key-env", default="OPENAI_API_KEY")
    run.add_argument("--temperature", type=float)
    run.add_argument("--max-tokens", type=int)
    run.add_argument("--timeout", type=float)
    run.add_argument("--max-turns", type=int)
    run.add_argument("--tools", help="comma-separated tool names")
    run.add_argument("--no-tools", action="store_true")
    run.add_argument("--task-id")
    run.add_argument("--model-name")
    run.add_argument(
        "--check", action="append", default=[], help="check as a JSON object"
    )
    run.add_argument("--checks-file", help="JSON array of check objects")
    run.add_argument("--output", help="write the task result to this JSON path")
    run.add_argument("--json", action="store_true")
    run.set_defaults(handler=_run)

    benchmark = subparsers.add_parser("benchmark", help="run a benchmark task suite")
    benchmark.add_argument(
        "tasks_path", nargs="?", help="task JSON/JSONL file or directory"
    )
    benchmark.add_argument(
        "--tasks", dest="tasks_option", help="task JSON/JSONL file or directory"
    )
    benchmark.add_argument("--suite-id", default="agent-harness")
    benchmark.add_argument("--adapter", choices=_ADAPTERS, default="minicpm5")
    benchmark.add_argument("--endpoint", "--base-url", dest="endpoint")
    benchmark.add_argument("--model")
    benchmark.add_argument("--name")
    benchmark.add_argument("--parser")
    benchmark.add_argument("--system-prompt")
    benchmark.add_argument(
        "--api-key", help="endpoint API key (prefer an environment variable)"
    )
    benchmark.add_argument("--api-key-env", default="OPENAI_API_KEY")
    benchmark.add_argument("--temperature", type=float)
    benchmark.add_argument("--max-tokens", type=int)
    benchmark.add_argument("--timeout", type=float)
    benchmark.add_argument("--max-turns", type=int)
    benchmark.add_argument("--output-dir")
    benchmark.add_argument("--repo-root")
    benchmark.add_argument(
        "--task-env-dir",
        help="directory containing task environments (task_id/environment)",
    )
    benchmark.add_argument("--metadata", help="suite metadata as a JSON object")
    benchmark.add_argument("--json", action="store_true")
    benchmark.set_defaults(handler=_benchmark)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"agent-harness: {exc}", file=sys.stderr)
        return 1
