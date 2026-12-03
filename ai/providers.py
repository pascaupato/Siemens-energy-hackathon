"""
Model providers for the server agent. Which one runs depends on which API key the server has (env vars, never in git,
never sent to the phone):

  groq        GROQ_API_KEY        model GROQ_MODEL (or GROQ_AGENT_MODEL; default llama-3.1-8b-instant), OpenAI-compatible
                                  if Groq rejects the model (retired / not on this plan) it switches to GROQ_FALLBACK_MODELS
                                  (comma list, default openai/gpt-oss-20b) for the rest of the server's life
                                  the demo / pitch default: ~2.3k input + ~0.1k output tokens per question (2 rounds)
  anthropic   ANTHROPIC_API_KEY   model ANTHROPIC_MODEL (default claude-opus-5-5)       needs `pip install anthropic`
  openai      OPENAI_API_KEY      model OPENAI_MODEL (default gpt-4.1-mini), OPENAI_BASE_URL  OpenAI-compatible, stdlib
  ollama      OLLAMA_MODEL        a local / LAN model (Ollama's OpenAI-compatible API at OLLAMA_BASE_URL, default
                                  http://localhost:11434/v1, e.g. an ssh tunnel to a GPU box). OLLAMA_API_KEY is the "key"
                                  for that model: optional, Ollama ignores it unless a proxy in front checks it.
                                  Enabled by OLLAMA_MODEL (start.sh sets it when Ollama answers and no cloud key is set).

AI_PROVIDER (or FSA_AGENT_PROVIDER) picks one when several are configured; otherwise cloud keys first, in the order
above, then Ollama. Every provider runs at temperature 0 where the API allows it (the cards never depend on it). A request may ask for
another configured provider by name (/api/chat {"provider": "groq"}).

Contract (docs/INTERFACES.md §10): a Provider keeps the conversation in its own API's format, so nothing is lost
between rounds (Anthropic thinking blocks, OpenAI tool_call ids):
  state = p.start(system, messages, tools)        messages: [{role: user|assistant, content: str}]; tools: Tool.spec()
  turn  = p.step(state)                           -> Turn(text, calls=[Call(id, name, input)], stop)
  p.add_results(state, turn, [(call, output_json_str, is_error)])
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class NoProvider(RuntimeError):
    """No API key configured for the requested provider."""


@dataclass
class Call:
    id: str
    name: str
    input: dict


@dataclass
class Turn:
    text: str | None
    calls: list[Call] = field(default_factory=list)
    stop: str = "end"            # "end" | "tool_use" | "refusal" | "max_tokens" | ...
    raw: object = None           # the provider's own message, kept for add_results


# ---------------------------------------------------------------- Anthropic (official SDK)
class AnthropicProvider:
    name = "anthropic"

    def __init__(self, key: str, model: str | None = None):
        import anthropic                                       # optional dependency: only when this provider is used
        self.client = anthropic.Anthropic(api_key=key, timeout=60, max_retries=1)
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
        self.sampling = {"temperature": 0}                     # same question -> same tool calls, as far as the API allows

    def start(self, system, messages, tools):
        return {"system": system, "tools": tools,
                "messages": [{"role": m["role"], "content": m["content"]} for m in messages]}

    def step(self, st) -> Turn:
        kw = dict(model=self.model, max_tokens=4000, system=st["system"], tools=st["tools"], messages=st["messages"],
                  betas=["server-side-fallback-2026-07-01"],
                  extra_body={"fallbacks": "default", "output_config": {"effort": "low"}})   # chat: short, fast answers
        try:
            r = self.client.beta.messages.create(**kw, **self.sampling)
        except Exception as e:                  # a model that refuses sampling parameters: drop them once, keep going
            if not self.sampling or "temperature" not in str(e).lower():
                raise
            self.sampling = {}
            r = self.client.beta.messages.create(**kw)
        if r.stop_reason == "refusal":
            return Turn(None, [], "refusal", r)
        text = "".join(b.text for b in r.content if b.type == "text").strip() or None
        calls = [Call(b.id, b.name, dict(b.input or {})) for b in r.content if b.type == "tool_use"]
        return Turn(text, calls, "tool_use" if calls else (r.stop_reason or "end"), r)

    def say(self, system: str, user: str, max_tokens: int = 80) -> str:
        """One short completion, no tools (the fast path: the server already called the tools)."""
        kw = dict(model=self.model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}],
                  betas=["server-side-fallback-2026-07-01"], extra_body={"fallbacks": "default", "output_config": {"effort": "low"}})
        try:
            r = self.client.beta.messages.create(**kw, **self.sampling)
        except Exception as e:
            if not self.sampling or "temperature" not in str(e).lower():
                raise
            self.sampling = {}
            r = self.client.beta.messages.create(**kw)
        return "".join(b.text for b in r.content if b.type == "text").strip()

    def add_results(self, st, turn, results):
        st["messages"].append({"role": "assistant", "content": turn.raw.content})     # keeps thinking + tool_use blocks
        st["messages"].append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err} for c, out, err in results]})


# ---------------------------------------------------------------- OpenAI-compatible (Groq, OpenAI), standard library
def model_rejected(code: int, body: str) -> bool:
    """True when an OpenAI-compatible API refused the MODEL (not the request): retired, unknown or not on this plan."""
    b = body.lower()
    return code in (400, 403, 404) and "model" in b and any(w in b for w in (
        "not found", "not_found", "does not exist", "decommissioned", "deprecated", "not available", "access", "permission",
        "invalid model", "model_not"))


class OpenAICompatProvider:
    def __init__(self, name: str, key: str, base: str, model: str, fallbacks: list[str] | None = None, timeout: float = 30):
        self.name, self.key, self.base, self.model, self.timeout = name, key, base.rstrip("/"), model, timeout
        self.fallbacks = [m for m in (fallbacks or []) if m and m != model]

    def start(self, system, messages, tools):
        return {"tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                             "parameters": t["input_schema"]}} for t in tools],
                "messages": [{"role": "system", "content": system}] +
                            [{"role": m["role"], "content": m["content"]} for m in messages]}

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def _complete(self, body: dict) -> dict:
        """POST with self.model; if the API rejects the model itself, move to the next fallback model and retry."""
        while True:
            try:
                return self._post({**body, "model": self.model})
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace") if hasattr(e, "read") else str(e)
                if not (self.fallbacks and model_rejected(e.code, detail)):
                    raise
                self.model = self.fallbacks.pop(0)

    def say(self, system: str, user: str, max_tokens: int = 80) -> str:
        """One short completion, no tools (the fast path: the server already called the tools)."""
        out = self._complete({"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                              "temperature": 0, "max_tokens": max_tokens})
        return (out["choices"][0]["message"].get("content") or "").strip()

    def say_stream(self, system: str, user: str, max_tokens: int = 80):
        """say() as it is written: yields text pieces (OpenAI-compatible stream=true, server-sent events)."""
        body = {"model": self.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0, "max_tokens": max_tokens, "stream": True}
        req = urllib.request.Request(self.base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    piece = (json.loads(data)["choices"][0].get("delta") or {}).get("content")
                except (ValueError, KeyError, IndexError):
                    continue
                if piece:
                    yield piece

    def step(self, st) -> Turn:
        out = self._complete({"messages": st["messages"], "tools": st["tools"], "tool_choice": "auto",
                              "temperature": 0, "max_tokens": 700})
        ch = out["choices"][0]
        msg = ch["message"]
        calls = []
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except ValueError:
                args = {"_unparsed": tc["function"].get("arguments")}      # run_tool rejects it -> error back to the model
            calls.append(Call(tc["id"], tc["function"]["name"], args if isinstance(args, dict) else {"_unparsed": args}))
        return Turn((msg.get("content") or "").strip() or None, calls,
                    "tool_use" if calls else ch.get("finish_reason") or "end", msg)

    def add_results(self, st, turn, results):
        m = turn.raw
        st["messages"].append({"role": "assistant", "content": m.get("content") or "", "tool_calls": m.get("tool_calls")})
        for c, out, _err in results:
            st["messages"].append({"role": "tool", "tool_call_id": c.id, "content": out})


# ---------------------------------------------------------------- registry
def groq_models() -> list[str]:
    """[model, fallback, ...] for Groq: GROQ_MODEL (or GROQ_AGENT_MODEL), then GROQ_FALLBACK_MODELS."""
    first = os.environ.get("GROQ_MODEL") or os.environ.get("GROQ_AGENT_MODEL") or "llama-3.1-8b-instant"
    rest = [m.strip() for m in os.environ.get("GROQ_FALLBACK_MODELS", "openai/gpt-oss-20b").split(",") if m.strip()]
    return [first] + [m for m in rest if m != first]


def ollama_provider(key: str):
    """Ollama through its OpenAI-compatible API. Local models are slower on the first call (loading): longer timeout."""
    return OpenAICompatProvider("ollama", os.environ.get("OLLAMA_API_KEY") or "ollama",
                                os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"), key,
                                timeout=float(os.environ.get("OLLAMA_TIMEOUT", 180)))


REGISTRY = {   # preference order: cloud keys (Groq first), then Ollama; AI_PROVIDER / FSA_AGENT_PROVIDER overrides
    "groq": ("GROQ_API_KEY", lambda k: OpenAICompatProvider("groq", k, "https://api.groq.com/openai/v1", groq_models()[0],
                                                            groq_models()[1:])),
    "anthropic": ("ANTHROPIC_API_KEY", lambda k: AnthropicProvider(k)),
    "openai": ("OPENAI_API_KEY", lambda k: OpenAICompatProvider("openai", k, os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                                                                os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"))),
    "ollama": ("OLLAMA_MODEL", ollama_provider),          # the env value is the model name
}


def available() -> list[str]:
    """Providers whose key is set, in preference order (FSA_AGENT_PROVIDER first)."""
    names = [n for n, (env, _) in REGISTRY.items() if os.environ.get(env)]
    pref = os.environ.get("AI_PROVIDER") or os.environ.get("FSA_AGENT_PROVIDER")
    return sorted(names, key=lambda n: n != pref)


def models() -> dict[str, str]:
    """{provider: model} for the configured providers (for /api/health; no key or client is created)."""
    m = {"groq": lambda: groq_models()[0], "anthropic": lambda: os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5"),
         "openai": lambda: os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"), "ollama": lambda: os.environ["OLLAMA_MODEL"]}
    return {n: m[n]() for n in available() if n in m}


def get(name: str | None = None):
    """The provider `name`, or the preferred configured one. NoProvider if its key is missing."""
    names = available()
    if name is None:
        if not names:
            raise NoProvider("no model configured: set GROQ_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY or OLLAMA_MODEL on the server")
        name = names[0]
    if name not in REGISTRY:
        raise NoProvider(f"unknown provider {name!r}; known: {', '.join(REGISTRY)}")
    env, make = REGISTRY[name]
    if not os.environ.get(env):
        raise NoProvider(f"provider {name!r} needs {env} on the server; configured: {', '.join(names) or 'none'}")
    return make(os.environ[env])
