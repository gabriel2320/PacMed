from __future__ import annotations

import json
import urllib.error
import urllib.request


def translate_to_spanish(text: str, ollama_url: str, model: str, timeout: int = 120) -> str:
    prompt = (
        "Traduce al español médico claro y fiel. No agregues información nueva. "
        "Conserva listas, unidades, dosis, nombres propios y referencias.\n\n"
        f"{text}"
    )
    return generate_text(prompt, ollama_url, model, timeout=timeout)


def generate_text(prompt: str, ollama_url: str, model: str, timeout: int = 120) -> str:
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{ollama_url.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"Ollama HTTP {exc.code}: {detail}") from exc
    return str(data.get("response", "")).strip()
