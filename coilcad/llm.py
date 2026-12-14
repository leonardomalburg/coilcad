"""Minimal chat-completions client for the Mistral API (tool calling).

Settings, later ones win:
  1. environment variables
       MISTRAL_API_KEY   required
       MISTRAL_MODEL     default: mistral-small-2603
       LLM_BASE_URL      default: https://api.mistral.ai/v1
                         (any OpenAI-compatible server also works, e.g. a
                         local Ollama at http://localhost:11434/v1)
  2. the settings saved from the app (Ctrl+E), in ~/.coilcad/config.json
  3. command-line options (--model)

Only the standard library is used, so there is no SDK version to track.
"""

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URL = "https://api.mistral.ai/v1"
DEFAULT_MODEL = "mistral-small-2603"
CONFIG_PATH = Path.home() / ".coilcad" / "config.json"


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    api_key: str = ""
    temperature: float = 0.0
    seed: int | None = 0
    timeout_s: int = 120

    @classmethod
    def from_env(cls, **overrides) -> "LLMConfig":
        cfg = cls(
            model=os.environ.get("MISTRAL_MODEL", DEFAULT_MODEL),
            base_url=os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL),
            api_key=os.environ.get("MISTRAL_API_KEY", os.environ.get("LLM_API_KEY", "")),
        )
        for k, v in load_saved().items():
            if k in ("model", "base_url", "api_key") and v:
                setattr(cfg, k, v)
        for k, v in overrides.items():
            if v is not None:
                setattr(cfg, k, v)
        return cfg

    @property
    def is_mistral(self) -> bool:
        return "mistral.ai" in self.base_url


def chat(cfg: LLMConfig, messages: list, tools: list) -> dict:
    """One chat-completions call. Returns the assistant message dict."""
    body = {
        "model": cfg.model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": cfg.temperature,
    }
    if cfg.seed is not None:
        # Mistral calls the sampling seed random_seed; OpenAI-style servers call it seed
        body["random_seed" if cfg.is_mistral else "seed"] = cfg.seed
    if cfg.is_mistral:
        body["parallel_tool_calls"] = False

    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    req = urllib.request.Request(cfg.base_url.rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout_s) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise LLMError(f"HTTP {e.code} from {cfg.base_url}: {detail}") from None
    except urllib.error.URLError as e:
        raise LLMError(f"cannot reach {cfg.base_url}: {e.reason}") from None
    return data["choices"][0]["message"]


def tool_result_message(cfg: LLMConfig, tool_call: dict, content: str) -> dict:
    msg = {"role": "tool", "tool_call_id": tool_call.get("id", ""), "content": content}
    if cfg.is_mistral:
        msg["name"] = tool_call["function"]["name"]
    return msg


# --------------------------------------------------------------------------
# saved settings and a connection check (used by the app's settings screen)
# --------------------------------------------------------------------------
def load_saved() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(cfg: LLMConfig, include_key: bool) -> Path:
    """Save model and URL; the API key only if asked (it is stored as plain text)."""
    data = {"model": cfg.model, "base_url": cfg.base_url}
    if include_key:
        data["api_key"] = cfg.api_key
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return CONFIG_PATH


def check_connection(cfg: LLMConfig) -> tuple[bool, str]:
    """List the models the key can use and check the chosen one is there.

    Costs no tokens. Returns (ok, message).
    """
    req = urllib.request.Request(cfg.base_url.rstrip("/") + "/models",
                                 headers={"Authorization": f"Bearer {cfg.api_key}"}
                                 if cfg.api_key else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "API key rejected (HTTP 401)"
        return False, f"HTTP {e.code} from {cfg.base_url}"
    except urllib.error.URLError as e:
        return False, f"cannot reach {cfg.base_url}: {e.reason}"
    ids = {m.get("id") for m in data.get("data", [])}
    aliases = {a for m in data.get("data", []) for a in (m.get("aliases") or [])}
    if cfg.model in ids or cfg.model in aliases:
        return True, f"connected; {cfg.model} is available"
    return False, f"key works, but '{cfg.model}' is not in the model list of this account"
