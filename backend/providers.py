"""Server-side OpenAI-compatible provider; demo mode remains the default."""
import os
import json
from urllib.request import Request, urlopen
from urllib.error import URLError

def generate(label, incoming, instructions=""):
    if os.getenv("AGENTSTUDIO_PROVIDER", "demo") == "demo":
        return f"[Demo: {label}] {incoming}"
    if os.getenv("AGENTSTUDIO_PROVIDER") != "openai":
        raise ValueError("Unsupported provider")
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ValueError("OPENAI_API_KEY is not configured")
    payload = {"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
               "messages": [{"role": "system", "content": instructions or f"You are the {label} agent."},
                            {"role": "user", "content": incoming}]}
    request = Request("https://api.openai.com/v1/chat/completions",
                      data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=60) as response:
            return json.load(response)["choices"][0]["message"]["content"]
    except (URLError, KeyError, IndexError, ValueError) as exc:
        raise ValueError("Model request failed; check server configuration") from exc
