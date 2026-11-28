from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from .core import ChatResponse, ToolCall


@dataclass(frozen=True)
class _Endpoint:
    base: str
    api_path: str


_ALLOWED_SCHEMES = {"http", "https"}


def _validate_url(url: str) -> None:
    """Reject non-http(s) schemes and missing hosts (no file/ftp/data)."""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise ValueError(f"unsupported URL scheme: {parsed.scheme!r} (only http/https allowed)")
    if not parsed.hostname:
        raise ValueError(f"URL is missing a host: {url!r}")


def _normalise_endpoint(base_url: str) -> _Endpoint:
    value = base_url.rstrip("/")
    _validate_url(value)
    parsed = urlparse(value)
    if parsed.path.rstrip("/").endswith("/v1"):
        root = value[: -len("/v1")]
        return _Endpoint(root, "/v1")
    if parsed.path.rstrip("/").endswith("/api"):
        root = value[: -len("/api")]
        return _Endpoint(root, "/api")
    return _Endpoint(value, "/v1")


def _has_authorization(request: urllib.request.Request) -> bool:
    names = {key.lower() for key in request.headers}
    names.update(key.lower() for key, _ in request.header_items())
    return "authorization" in names


def _host_key(url: str) -> tuple[str, int | None]:
    parsed = urlparse(url)
    return (parsed.hostname or "").lower(), parsed.port


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block unsafe redirects: bad schemes, and cross-host redirects carrying Authorization."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl)
        if _has_authorization(req) and _host_key(newurl) != _host_key(req.full_url):
            raise RuntimeError(
                f"blocked cross-host redirect carrying Authorization to {newurl}"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout: float = 180.0,
        api_key_env: str = "OPENAI_API_KEY",
    ) -> None:
        self.endpoint = _normalise_endpoint(base_url)
        self.model = model
        self.api_key = api_key or (os.environ.get(api_key_env, "") if api_key_env else "")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_SafeRedirectHandler())

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        url = self.endpoint.base + path
        _validate_url(url)
        request = urllib.request.Request(
            url,
            data=data,
            headers=self._headers(),
            method=method,
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"model endpoint returned {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"model endpoint unavailable: {exc.reason}") from exc
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("model endpoint returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise RuntimeError("model endpoint returned a non-object JSON response")
        return value

    def models(self) -> list[str]:
        payload = self._request("GET", self.endpoint.api_path + "/models")
        rows = payload.get("data", [])
        if not isinstance(rows, list):
            return []
        return [str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")]

    def health(self) -> dict[str, Any]:
        models = self.models()
        return {"ok": True, "endpoint": self.endpoint.base, "models": models}

    @staticmethod
    def _tool_calls(message: dict[str, Any]) -> list[ToolCall]:
        raw_calls = message.get("tool_calls") or []
        if not isinstance(raw_calls, list):
            return []
        calls: list[ToolCall] = []
        for raw in raw_calls:
            if not isinstance(raw, dict):
                continue
            function = raw.get("function") or {}
            if not isinstance(function, dict):
                continue
            name = function.get("name")
            if not name:
                continue
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    calls.append(
                        ToolCall(
                            name=str(name),
                            arguments={},
                            call_id=str(raw.get("id", "")),
                            raw=raw,
                            error="invalid tool arguments",
                        )
                    )
                    continue
            if not isinstance(arguments, dict):
                calls.append(
                    ToolCall(
                        name=str(name),
                        arguments={},
                        call_id=str(raw.get("id", "")),
                        raw=raw,
                        error="invalid tool arguments",
                    )
                )
                continue
            calls.append(ToolCall(name=str(name), arguments=arguments, call_id=str(raw.get("id", "")), raw=raw))
        return calls

    def chat(
        self,
        messages: list[dict[str, Any]],
        max_tokens: int = 512,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        stop: list[str] | str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> ChatResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if tools is not None:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
        if stop is not None:
            body["stop"] = stop
        if extra:
            body.update(extra)
        payload = self._request("POST", self.endpoint.api_path + "/chat/completions", body)
        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise RuntimeError("model endpoint returned no choices")
        message = choices[0].get("message") or {}
        if not isinstance(message, dict):
            message = {}
        content = message.get("content") or ""
        reasoning = message.get("reasoning_content") or ""
        if not content and reasoning:
            content = reasoning
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        return ChatResponse(
            content=str(content),
            reasoning=str(reasoning),
            tool_calls=self._tool_calls(message),
            usage=dict(usage),
            raw=payload,
        )
