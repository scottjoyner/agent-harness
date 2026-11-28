from __future__ import annotations

import ast
import html
import json
import re
from typing import Any, Callable

from .core import ToolCall


_NATIVE_RE = re.compile(r"<\|tool_call_start\|>(.*?)(?:<\|tool_call_end\|>|$)", re.DOTALL)
_REFINED_CALL_RE = re.compile(
    r"<tool_call\s+name=[\"']([^\"']+)[\"'][^>]*>(.*?)(?:<tool_call>|</tool_call>|\u276e\u276e\u276e|\\u276e\\u276e\\u276e)",
    re.DOTALL | re.IGNORECASE,
)
_CANONICAL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)
_FUNCTION_RE = re.compile(
    r"<function\s+name=[\"']([^\"']+)[\"'][^>]*>(.*?)</function\s*>",
    re.DOTALL | re.IGNORECASE,
)
_PARAM_RE = re.compile(r"<param\s+name=[\"']([^\"']+)[\"'][^>]*>(.*?)</param\s*>", re.DOTALL | re.IGNORECASE)
_BAD_BASH_RE = re.compile(r"<bash\s+command=[\"']([^\"']*)[\"'][^>]*>", re.IGNORECASE)
_CODE_RE = re.compile(r"```(?:bash|sh|shell)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_INLINE_RE = re.compile(r"`([^`\n]+)`")


def _json_object(raw: str) -> dict[str, Any] | None:
    value = raw.strip().strip("`").strip()
    try:
        parsed = json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _balanced_json_objects(text: str) -> list[dict[str, Any]]:
    spans: list[tuple[int, int]] = []
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                spans.append((start, index + 1))
                start = None
    result: list[dict[str, Any]] = []
    for start, end in spans:
        value = _json_object(text[start:end])
        if value is not None and ("name" in value or "function" in value):
            result.append(value)
    return result


def parse_openai_tool_calls(message: dict[str, Any]) -> list[ToolCall]:
    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        return []
    calls: list[ToolCall] = []
    for raw in raw_calls:
        if not isinstance(raw, dict):
            continue
        function = raw.get("function") or {}
        if not isinstance(function, dict) or not function.get("name"):
            continue
        arguments = function.get("arguments", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                calls.append(
                    ToolCall(
                        str(function["name"]),
                        {},
                        str(raw.get("id", "")),
                        raw,
                        error="invalid tool arguments",
                    )
                )
                continue
        if not isinstance(arguments, dict):
            calls.append(
                ToolCall(
                    str(function["name"]),
                    {},
                    str(raw.get("id", "")),
                    raw,
                    error="invalid tool arguments",
                )
            )
            continue
        calls.append(ToolCall(str(function["name"]), arguments, str(raw.get("id", "")), raw))
    return calls


def parse_native_tool_calls(text: str) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for obj in _balanced_json_objects(text):
        name = obj.get("name")
        arguments = obj.get("arguments")
        if name is None and isinstance(obj.get("function"), dict):
            function = obj["function"]
            name = function.get("name")
            arguments = function.get("parameters", function.get("arguments"))
        if arguments is None:
            arguments = obj.get("parameters")
        if name and isinstance(arguments, dict):
            calls.append(ToolCall(str(name), arguments))
    return calls


def parse_refined_tool_calls(text: str) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for match in _REFINED_CALL_RE.finditer(text):
        arguments = _json_object(match.group(2))
        if arguments is not None:
            calls.append(ToolCall(match.group(1), arguments, raw=match.group(0)))
    if calls:
        return calls
    for match in _CANONICAL_RE.finditer(text):
        arguments = _json_object(match.group(1))
        if arguments is not None:
            name = arguments.get("name")
            if name:
                calls.append(ToolCall(str(name), arguments.get("arguments", arguments.get("args", {})) if isinstance(arguments.get("arguments", arguments.get("args", {})), dict) else {}, raw=match.group(0)))
    return calls


def _strip_cdata(value: str) -> str:
    value = value.strip()
    if value.startswith("<![CDATA[") and value.endswith("]]>"):
        return value[9:-3].strip()
    return html.unescape(value).strip()


def _looks_like_command(command: str) -> bool:
    first = command.splitlines()[0].strip().lstrip("$ ").lower()
    return bool(first) and bool(re.search(r"\b(?:echo|printf|cat|find|ls|mkdir|touch|cp|mv|grep|wc|df|free|pwd|date|uptime|chmod|tar|python|bash|sh|rm|whoami|nproc)\b", first))


def parse_minicpm5_tool_calls(text: str) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for match in _FUNCTION_RE.finditer(text):
        name = match.group(1)
        params: dict[str, Any] = {}
        for param in _PARAM_RE.finditer(match.group(2)):
            params[param.group(1)] = _strip_cdata(param.group(2))
        if name.lower() == "bash" and "command" in params:
            calls.append(ToolCall("bash", {"command": params["command"]}, raw=match.group(0)))
        elif params:
            calls.append(ToolCall(name, params, raw=match.group(0)))
    if calls:
        return calls
    for match in _BAD_BASH_RE.finditer(text):
        calls.append(ToolCall("bash", {"command": match.group(1)}, raw=match.group(0)))
    if calls:
        return calls
    for match in _CODE_RE.finditer(text):
        command = match.group(1).strip()
        if _looks_like_command(command):
            calls.append(ToolCall("bash", {"command": command}, raw=match.group(0)))
    if calls:
        return calls
    for match in _INLINE_RE.finditer(text):
        command = match.group(1).strip()
        if _looks_like_command(command):
            calls.append(ToolCall("bash", {"command": command}, raw=match.group(0)))
    if calls:
        return calls
    return parse_native_tool_calls(text)


def _literal(node: ast.AST) -> Any:
    return ast.literal_eval(node)


def parse_lfm25_tool_calls(text: str) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for match in _NATIVE_RE.finditer(text):
        body = match.group(1).strip()
        if not body:
            continue
        try:
            expression = ast.parse(body, mode="eval").body
        except (SyntaxError, ValueError, MemoryError):
            continue
        expressions = expression.elts if isinstance(expression, ast.List) else [expression]
        for item in expressions:
            if not isinstance(item, ast.Call) or item.args or not isinstance(item.func, ast.Name):
                continue
            try:
                arguments = {keyword.arg: _literal(keyword.value) for keyword in item.keywords if keyword.arg is not None}
            except (ValueError, TypeError, MemoryError, RecursionError):
                continue
            calls.append(ToolCall(item.func.id, arguments, raw=match.group(0)))
    return calls


_POS_ARG_MAP = {
    "readfile": ("read", ("path",)),
    "read_file": ("read", ("path",)),
    "readfile": ("read", ("path",)),
    "read": ("read", ("path",)),
    "writefile": ("write", ("path", "content")),
    "write_file": ("write", ("path", "content")),
    "write": ("write", ("path", "content")),
    "editfile": ("edit", ("path", "old_string", "new_string")),
    "edit_file": ("edit", ("path", "old_string", "new_string")),
    "edit": ("edit", ("path",)),
    "bash": ("bash", ("command",)),
    "shell": ("bash", ("command",)),
    "execute": ("bash", ("command",)),
    "listfiles": ("list", ("path",)),
    "list": ("list", ("path",)),
    "searchfiles": ("search", ("pattern",)),
    "search": ("search", ("pattern",)),
}


def _normalize_func_name(name: str) -> str:
    # Convert camelCase like readFile -> read_file or readfile
    # Also handle snake_case already
    lower = name.lower()
    # Try direct lookup first
    return lower.replace("_", "").replace("-", "")


def parse_notools_tool_calls(text: str) -> list[ToolCall]:
    calls: list[ToolCall] = []
    # First try LFM25-style native expressions inside <|tool_call_start|> markers
    for match in _NATIVE_RE.finditer(text):
        body = match.group(1).strip()
        if not body:
            continue
        try:
            expression = ast.parse(body, mode="eval").body
        except (SyntaxError, ValueError, MemoryError):
            continue
        expressions = expression.elts if isinstance(expression, ast.List) else [expression]
        for item in expressions:
            if not isinstance(item, ast.Call) or not isinstance(item.func, ast.Name):
                continue
            func_name = item.func.id
            norm_name = func_name.lower()
            # Try exact match first, then stripped
            lookup_name = norm_name.replace("_", "").replace("-", "")
            mapping = None
            if lookup_name in _POS_ARG_MAP:
                mapping = _POS_ARG_MAP[lookup_name]
            elif norm_name in _POS_ARG_MAP:
                mapping = _POS_ARG_MAP[norm_name]
            else:
                # Try original lookup
                lookup_key = func_name.lower()
                if lookup_key in _POS_ARG_MAP:
                    mapping = _POS_ARG_MAP[lookup_key]
            if mapping is None:
                continue
            target_name, arg_keys = mapping
            # Collect positional args as literal values
            pos_args: list[Any] = []
            for arg in item.args:
                try:
                    pos_args.append(_literal(arg))
                except (ValueError, TypeError, MemoryError, RecursionError):
                    pos_args.append(str(arg))
            # Collect keyword args
            kw_args: dict[str, Any] = {}
            for keyword in item.keywords:
                if keyword.arg is not None:
                    try:
                        kw_args[keyword.arg] = _literal(keyword.value)
                    except (ValueError, TypeError, MemoryError, RecursionError):
                        kw_args[keyword.arg] = str(keyword.value)
            # Merge: positional first, then keyword overrides
            args: dict[str, Any] = {}
            for idx, key in enumerate(arg_keys):
                if idx < len(pos_args):
                    args[key] = pos_args[idx]
            args.update(kw_args)
            # Filter out empty optional keys at end if needed
            if args:
                calls.append(ToolCall(target_name, args, raw=match.group(0)))
    # Also try plain Python function call syntax without the native markers
    # Look for patterns like `readFile("/path")`
    # This handles cases where the model writes Python expressions directly
    _NOTOOLS_FUNC_RE = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(([^)]*)\)")
    # We'll rely on the native regex approach above; if no calls found, try a broader approach
    # But don't duplicate - the native regex covers the main case.
    return calls


PARSERS: dict[str, Callable[[str], list[ToolCall]]] = {
    "openai": lambda _text: [],
    "native": parse_native_tool_calls,
    "refined": parse_refined_tool_calls,
    "minicpm5": parse_minicpm5_tool_calls,
    "lfm25": parse_lfm25_tool_calls,
    "notools": parse_notools_tool_calls,
}


def parse_tool_calls(text: str, dialect: str = "native") -> list[ToolCall]:
    parser = PARSERS.get(dialect)
    if parser is None:
        raise ValueError(f"unknown tool-call dialect: {dialect}")
    return parser(text)
