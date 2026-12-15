"""Server-side OpenAI-compatible provider; demo mode remains the default."""
import os
import json
from urllib.request import Request, urlopen
from urllib.error import URLError

def generate(label, incoming, instructions=""):
    if os.getenv("AGENTSTUDIO_PROVIDER", "demo") == "demo":
        return f"[Demo: {label}] {incoming}"
    provider = os.getenv("AGENTSTUDIO_PROVIDER")
    configs = {
        "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
        "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "GROQ_MODEL", ""),
        "ollama": (os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/v1/chat/completions", "", "OLLAMA_MODEL", "llama3.2"),
    }
    if provider not in configs:
        raise ValueError("Unsupported provider")
    url, key_name, model_name, default_model = configs[provider]
    key = os.getenv(key_name) if key_name else None
    if key_name and not key:
        raise ValueError(f"{key_name} is not configured")
    model = os.getenv(model_name, default_model)
    if not model:
        raise ValueError(f"{model_name} is not configured")
    payload = {"model": model,
               "messages": [{"role": "system", "content": instructions or f"You are the {label} agent."},
                            {"role": "user", "content": incoming}]}
    if provider == "ollama":
        payload["max_tokens"] = 768
        payload["temperature"] = 0
        if label in ("Literature writer", "Comparative analyst"):
            payload["response_format"] = {"type": "json_object"}
            payload["messages"][0]["content"] += "\nReturn a JSON object with a single key items containing the requested list."
    timeout = int(os.getenv("AGENTSTUDIO_MODEL_TIMEOUT", "180" if provider == "ollama" else "60"))
    request = Request(url,
                      data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)["choices"][0]["message"]["content"]
    except TimeoutError as exc:
        raise ValueError("Model response timed out; increase AGENTSTUDIO_MODEL_TIMEOUT or use a faster model") from exc
    except (URLError, KeyError, IndexError, ValueError) as exc:
        raise ValueError("Model request failed; check server configuration") from exc
