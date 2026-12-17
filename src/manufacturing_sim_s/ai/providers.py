"""User-selected model connections. No ambient proxy, redirect or provider fallback."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ENDPOINTS = {
    "ollama": "http://127.0.0.1:11434",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "openai_compatible": "",
}
KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
HOME = Path(os.getenv("MFG_HOME", Path.home() / ".manufacturing_sim_s")).resolve()


def identifier(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError("Use 1–64 letters, numbers, underscores or hyphens.")
    return name


def save_json(path, value):
    from tempfile import NamedTemporaryFile
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
    Path(stream.name).replace(path)


@dataclass(frozen=True)
class Profile:
    provider: str
    model: str
    base_url: str = ""
    offline: bool = True
    vision: bool = True
    structured: bool = False
    tools: bool = False

    def __post_init__(self):
        if self.provider not in ENDPOINTS or not re.fullmatch(r"[\w./:-]{1,180}", self.model) or ".." in self.model:
            raise ValueError("Choose a supported provider and a valid model ID.")
        if not all(isinstance(x, bool) for x in (self.offline, self.vision, self.structured, self.tools)):
            raise ValueError("Profile flags must be boolean.")
        url = urlsplit(self.endpoint)
        local = url.hostname in ("127.0.0.1", "localhost", "::1")
        if (not url.hostname or url.username is not None or url.query or url.fragment
                or url.scheme not in ("http", "https") or "\\" in self.endpoint
                or any(c.isspace() for c in self.endpoint)):
            raise ValueError("Enter an HTTP(S) API base URL without credentials or query strings.")
        if self.offline and not local:
            raise ValueError("Offline mode only allows loopback addresses.")
        if not local and url.scheme != "https":
            raise ValueError("Remote connections require HTTPS.")

    @property
    def endpoint(self):
        return (self.base_url or ENDPOINTS[self.provider]).rstrip("/")

    @property
    def key_id(self):
        return hashlib.sha256(f"{self.provider}|{self.endpoint}|{self.model}".encode()).hexdigest()

    def save(self, name, token=""):
        path = HOME / "profiles" / (identifier(name) + ".json")
        if token:
            import keyring
            keyring.set_password("manufacturing-sim-s", self.key_id, token)
        save_json(path, asdict(self))

    @classmethod
    def load(cls, name):
        return cls(**json.loads((HOME / "profiles" / (identifier(name) + ".json")).read_text()))


class Provider:
    def __init__(self, profile, *, token=None, transport=None):
        self.profile = profile
        self.transport = transport
        self.token = token

    def _key(self):
        if self.token is not None:
            return self.token
        p = self.profile
        if p.endpoint == ENDPOINTS[p.provider] and p.provider in KEYS and os.getenv(KEYS[p.provider]):
            return os.environ[KEYS[p.provider]]
        import keyring
        from keyring.errors import KeyringError
        try:
            return keyring.get_password("manufacturing-sim-s", p.key_id) or ""
        except KeyringError:
            return ""

    def request(self, path, body=None, headers=None):
        try:
            with httpx.Client(trust_env=False, timeout=httpx.Timeout(120, connect=5),
                              transport=self.transport, follow_redirects=False) as client:
                url = self.profile.endpoint + path
                response = client.get(url, headers=headers) if body is None else client.post(
                    url, headers=headers, json=body)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            raise ValueError(f"Provider returned HTTP {exc.response.status_code}. Check model and credentials.") from None
        except (httpx.HTTPError, ValueError):
            raise ValueError("Model connection failed. Check endpoint and service availability.") from None

    def complete(self, prompt, image=None):
        p = self.profile
        if image and not p.vision:
            raise ValueError("This profile is text-only. Describe the layout or choose a vision model.")
        encoded = base64.b64encode(image).decode() if image else None
        token = self._key()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            if p.provider == "gemini":
                parts = [{"text": prompt}]
                if encoded:
                    parts.append({"inline_data": {"mime_type": "image/png", "data": encoded}})
                body = {"contents": [{"parts": parts}]}
                if p.structured:
                    body["generationConfig"] = {"responseMimeType": "application/json"}
                data = self.request(f"/models/{p.model}:generateContent", body, {"x-goog-api-key": token})
                return data["candidates"][0]["content"]["parts"][0]["text"]
            if p.provider == "anthropic":
                content = [{"type": "text", "text": prompt}]
                if encoded:
                    content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": encoded}})
                data = self.request("/messages", {"model": p.model, "max_tokens": 4096,
                    "messages": [{"role": "user", "content": content}]},
                    {"x-api-key": token, "anthropic-version": "2023-06-01"})
                return next(block["text"] for block in data["content"] if block["type"] == "text")
            message = {"role": "user", "content": prompt}
            body = {"model": p.model, "messages": [message], "stream": False}
            if p.provider == "ollama":
                if encoded:
                    message["images"] = [encoded]
                if p.structured:
                    body["format"] = "json"
                return self.request("/api/chat", body, headers)["message"]["content"]
            if encoded:
                message["content"] = [{"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}}]
            if p.structured:
                body["response_format"] = {"type": "json_object"}
            return self.request("/chat/completions", body, headers)["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, StopIteration):
            raise ValueError("The provider returned no usable response.") from None

    def _probe_tools(self):
        # A synthetic echo tool is only advertised. No returned call is executed.
        p = self.profile
        token = self._key()
        schema = {"type": "object", "properties": {}}
        tool = {"name": "check", "description": "Confirm connectivity", "parameters": schema}
        message = {"role": "user", "content": "Call check once."}
        if p.provider == "gemini":
            data = self.request(f"/models/{p.model}:generateContent", {
                "contents": [{"parts": [{"text": message["content"]}]}],
                "tools": [{"functionDeclarations": [tool]}]}, {"x-goog-api-key": token})
            return any("functionCall" in part for part in data["candidates"][0]["content"]["parts"])
        body = {"model": p.model, "messages": [message]}
        if p.provider == "anthropic":
            tool["input_schema"] = tool.pop("parameters")
            data = self.request("/messages", {**body, "tools": [tool], "max_tokens": 100},
                                {"x-api-key": token, "anthropic-version": "2023-06-01"})
            return any(block["type"] == "tool_use" for block in data["content"])
        data = self.request("/chat/completions",
                            {**body, "tools": [{"type": "function", "function": tool}]},
                            {"Authorization": f"Bearer {token}"} if token else {})
        return bool(data["choices"][0]["message"].get("tool_calls"))

    def check(self):
        p = self.profile
        if p.provider == "ollama":
            caps = self.request("/api/show", {"model": p.model}).get("capabilities")
            if caps is not None:
                return {"vision": "vision" in caps, "tools": "tools" in caps, "structured": True}
        from io import BytesIO
        from PIL import Image
        prompt = 'Return the JSON object {"ok":true}.'
        structured = False
        try:
            test = Provider(replace(p, structured=True), token=self.token, transport=self.transport)
            structured = json.loads(test.complete(prompt)) == {"ok": True}
        except (TypeError, ValueError):
            self.complete(prompt)
        vision = tools = False
        if p.vision:
            image = BytesIO()
            Image.new("RGB", (128, 128), "blue").save(image, format="PNG")
            try:
                answer = self.complete('Identify the solid color as JSON {"color":"..."}', image.getvalue())
                vision = "blue" in answer.lower()
            except (ValueError, AttributeError):
                pass
        try:
            tools = self._probe_tools()
        except (ValueError, KeyError, TypeError, IndexError):
            pass
        return {"vision": vision, "tools": tools, "structured": structured}


def local_models():
    return [item["name"] for item in Provider(Profile("ollama", "local")).request("/api/tags")["models"]]
