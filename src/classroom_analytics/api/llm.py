"""Client for a local Ollama server. Classroom text never leaves this machine.

The feature is off until ``INTERACTIQ_LLM_MODEL`` is set. Only loopback addresses are
accepted, and Ollama's cloud-hosted model tags are refused, because both would send
student data to another computer.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
import numpy as np
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
CONTEXT_TOKENS = 4096


class LlmError(RuntimeError):
    """The local model could not produce a usable answer. The message is safe to show."""


def _url() -> str:
    url = os.environ.get("INTERACTIQ_OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    if urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise LlmError("INTERACTIQ_OLLAMA_URL must point to this machine.")
    return url


def _local_model(name: str) -> str:
    model = os.environ.get(name, "").strip()
    if model.endswith("cloud"):
        raise LlmError(f"{name} names a cloud model. Use a model that runs on this machine.")
    return model


def model_name() -> str:
    return _local_model("INTERACTIQ_LLM_MODEL")


def embed_model_name() -> str:
    return _local_model("INTERACTIQ_EMBED_MODEL")


def timeout_s() -> float:
    return float(os.environ.get("INTERACTIQ_LLM_TIMEOUT_S", "300") or 300)


def status() -> dict[str, Any]:
    """Whether AI features can run now. Never raises."""
    report: dict[str, Any] = {"enabled": False, "ready": False, "model": None, "embed_model": None}
    try:
        report["model"] = model_name() or None
        report["embed_model"] = embed_model_name() or None
        report["enabled"] = bool(report["model"])
        if not report["enabled"]:
            report["reason"] = "No local language model is configured."
            return report
        response = httpx.get(f"{_url()}/api/tags", timeout=3.0)
        response.raise_for_status()
        names = {str(row.get("name")) for row in response.json().get("models") or []}
        installed = {name.removesuffix(":latest") for name in names} | names
        report["ready"] = report["model"] in installed
        report["embed_ready"] = report["embed_model"] in installed if report["embed_model"] else False
        if not report["ready"]:
            report["reason"] = "The configured model is not installed on this server."
    except LlmError as exc:
        report["reason"] = str(exc)
    except (httpx.HTTPError, ValueError):
        report["reason"] = "The local model service is not running."
    return report


def _post(path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
    try:
        response = httpx.post(f"{_url()}{path}", json=body, timeout=httpx.Timeout(timeout, connect=5.0))
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException as exc:
        raise LlmError("The local model took too long to answer. Try again when the server is less busy.") from exc
    except httpx.HTTPStatusError as exc:
        raise LlmError(f"The local model service returned an error ({exc.response.status_code}).") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise LlmError("The local model service is not running.") from exc


def generate(system: str, prompt: str, schema: type[T], *, max_tokens: int = 700) -> tuple[T, dict[str, Any]]:
    """Ask for JSON that matches ``schema``. Invalid output is retried once, then rejected."""
    model = model_name()
    if not model:
        raise LlmError("No local language model is configured.")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    started = time.monotonic()
    for attempt in range(2):
        reply = _post(
            "/api/chat",
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "think": False,
                "format": schema.model_json_schema(),
                "keep_alive": "60s",
                "options": {"temperature": 0.2, "num_ctx": CONTEXT_TOKENS, "num_predict": max_tokens, "seed": 1 + attempt},
            },
            timeout_s(),
        )
        content = str((reply.get("message") or {}).get("content") or "")
        try:
            answer = schema.model_validate_json(content)
        except ValidationError as exc:
            problem = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:3])
            messages = messages[:2] + [
                {"role": "assistant", "content": content[:1500]},
                {"role": "user", "content": f"That did not match the required JSON ({problem}). Answer again, shorter."},
            ]
            continue
        return answer, {
            "model": model,
            "latency_s": round(time.monotonic() - started, 1),
            "prompt_tokens": reply.get("prompt_eval_count"),
            "output_tokens": reply.get("eval_count"),
            "attempts": attempt + 1,
        }
    raise LlmError("The local model did not return a usable answer.")


def embed(texts: list[str], *, query: bool = False, task: str = "Find the lesson passage that answers the question") -> np.ndarray:
    """Unit-length vectors, one row per text. Questions and passages are encoded differently."""
    model = embed_model_name()
    if not model:
        raise LlmError("No embedding model is configured.")
    if query and model.startswith("qwen3-embedding"):
        texts = [f"Instruct: {task}\nQuery: {text}" for text in texts]
    rows: list[list[float]] = []
    for start in range(0, len(texts), 16):
        body = {"model": model, "input": texts[start : start + 16], "keep_alive": "60s", "truncate": True}
        rows.extend(_post("/api/embed", body, timeout_s()).get("embeddings") or [])
    vectors = np.asarray(rows, dtype=np.float32)
    if vectors.ndim != 2 or vectors.shape[0] != len(texts):
        raise LlmError("The embedding model returned an unexpected answer.")
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


def unload() -> None:
    """Free model memory before audio analysis. Best effort."""
    try:
        for name in {model_name(), embed_model_name()} - {""}:
            httpx.post(f"{_url()}/api/generate", json={"model": name, "keep_alive": 0}, timeout=5.0)
    except (LlmError, httpx.HTTPError):
        return


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
