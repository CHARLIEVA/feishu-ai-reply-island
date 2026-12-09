"""Dual LLM backend supporting OpenAI Responses API and local Codex CLI."""
from __future__ import annotations

import json
import os
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from config import PROJECT_DIR, codex_cli_path, get_openai_api_key, get_openai_base_url, load_config


class LLMError(RuntimeError):
    pass


def backend_status(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    return {
        "active": cfg.get("backend", "openai"),
        "openai_configured": bool(get_openai_api_key(cfg)),
        "openai_model": cfg.get("openai_model", "gpt-4.1-mini"),
        "codex_available": bool(codex_cli_path()),
        "codex_model": cfg.get("codex_model", ""),
    }


def _extract_responses_text(payload: dict[str, Any]) -> str:
    if payload.get("status") not in (None, "completed"):
        raise LLMError(f"OpenAI 响应未完成 (status={payload.get('status')})")
    if isinstance(payload.get("output_text"), str) and payload["output_text"].strip():
        return payload["output_text"].strip()
    parts: list[str] = []
    for item in payload.get("output", []):
        if item.get("type") == "message":
            for content in item.get("content", []):
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    parts.append(content["text"])
    if parts:
        return "\n".join(parts).strip()
    # Fallback for chat.completions-style payloads
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        msg = choices[0].get("message", {})
        if isinstance(msg.get("content"), str):
            return msg["content"].strip()
    raise LLMError("模型未返回有效文本内容")


def _parse_json_relaxed(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        obj = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            obj = json.loads(text[start : end + 1])
        else:
            raise LLMError(f"模型返回非 JSON 内容：{text[:180]}") from None
    if not isinstance(obj, dict):
        raise LLMError("模型返回格式不是 JSON 对象")
    return obj


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _call_openai(
    system_prompt: str,
    user_prompt: str,
    schema_name: str,
    schema: dict[str, Any],
    model: str,
    base_url: str,
    api_key: str,
    max_output_tokens: int = 1200,
    timeout: int = 55,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not api_key:
        raise LLMError("请在控制台配置 API Key，或切换到 Codex CLI。")

    body: dict[str, Any] = {
        "model": model,
        "store": False,
        "instructions": system_prompt,
        "input": [{"role": "user", "content": user_prompt}],
        "text": {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "strict": True,
                "schema": schema,
            }
        },
        "max_output_tokens": max_output_tokens,
    }
    if model.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")):
        body["reasoning"] = {"effort": "low"}

    url = f"{base_url.rstrip('/')}/responses"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    trust_store = PROJECT_DIR / "certificates" / "cacert.pem"
    tls = ssl.create_default_context()
    if trust_store.is_file():
        tls.load_verify_locations(cafile=trust_store)
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=tls))
    started = time.monotonic()
    try:
        with opener.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise LLMError("OpenAI API 密钥无效或无权访问该模型，可一键切换为本地 Codex CLI。") from None
        if exc.code == 404:
            raise LLMError(f"模型 {model} 不存在或无权限，请调整模型名称或切换为 Codex CLI。") from None
        if exc.code == 429:
            raise LLMError("OpenAI API 请求超限或余额不足，可切换为本地 Codex CLI。") from None
        raise LLMError(f"OpenAI API 调用失败（HTTP {exc.code}）。") from None
    except urllib.error.URLError as exc:
        raise LLMError(f"无法连接 OpenAI 服务：{exc.reason}") from None
    except TimeoutError:
        raise LLMError("OpenAI 请求超时，请稍后重试。") from None

    raw_text = _extract_responses_text(payload)
    parsed = _parse_json_relaxed(raw_text)
    meta = {
        "backend": "openai",
        "model": payload.get("model") or model,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }
    return parsed, meta


def _call_codex(
    system_prompt: str,
    user_prompt: str,
    schema: dict[str, Any],
    model: str = "",
    timeout: int = 90,
) -> tuple[dict[str, Any], dict[str, Any]]:
    binary = codex_cli_path()
    if not binary:
        raise LLMError("本机未找到 codex CLI，请安装或切换为 OpenAI API。")

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="feishu-ka-codex-") as tmpdir:
        tmp = Path(tmpdir)
        schema_path = tmp / "schema.json"
        out_path = tmp / "output.json"
        schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")

        combined_prompt = (
            "你现在处于纯文本知识总结模式。严禁调用任何命令行工具、严禁读写文件、严禁联网搜索，"
            "只根据下方【检索证据】直接输出符合 JSON Schema 的严格 JSON。\n\n"
            f"【系统指令】\n{system_prompt}\n\n"
            f"【输入内容】\n{user_prompt}\n"
        )

        cmd = [
            binary,
            "exec",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "-C",
            tmpdir,
            "--color",
            "never",
            "--output-schema",
            str(schema_path),
            "-o",
            str(out_path),
            "-",
        ]
        if model:
            cmd.extend(["-m", model])
        else:
            cmd.extend(["-c", 'model_reasoning_effort="low"'])

        env = os.environ.copy()
        local_bin = os.path.expanduser("~/.local/bin")
        env["PATH"] = f"{local_bin}:/opt/homebrew/bin:/usr/local/bin:{env.get('PATH', '')}"
        try:
            proc = subprocess.run(
                cmd,
                input=combined_prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise LLMError("Codex CLI 响应超时，可重试或切换为 OpenAI API。") from None

        if out_path.is_file() and out_path.read_text(encoding="utf-8").strip():
            raw_text = out_path.read_text(encoding="utf-8").strip()
        elif proc.returncode == 0 and proc.stdout.strip():
            raw_text = proc.stdout.strip()
        else:
            err = (proc.stderr or proc.stdout or "").strip()[-300:]
            raise LLMError(f"Codex CLI 执行失败 (code={proc.returncode}): {err}")

    parsed = _parse_json_relaxed(raw_text)
    meta = {
        "backend": "codex",
        "model": model or "codex-default",
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }
    return parsed, meta


def call_structured(
    system_prompt: str,
    user_prompt: str,
    schema_name: str,
    schema: dict[str, Any],
    cfg: dict[str, Any] | None = None,
    backend_override: str | None = None,
    max_output_tokens: int = 1200,
    timeout: int = 60,
    api_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    cfg = cfg or load_config()
    backend = (backend_override or cfg.get("backend") or "openai").strip().lower()
    if backend == "codex":
        return _call_codex(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=schema,
            model=str(cfg.get("codex_model") or "").strip(),
            timeout=max(timeout, 90),
        )
    return _call_openai(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema_name=schema_name,
        schema=schema,
        model=str(cfg.get("openai_model") or "gpt-4.1-mini").strip(),
        base_url=get_openai_base_url(cfg),
        api_key=get_openai_api_key(cfg) if api_key is None else api_key,
        max_output_tokens=max_output_tokens,
        timeout=timeout,
    )
