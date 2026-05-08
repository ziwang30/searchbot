from ollama import Client

from .config import OLLAMA_HOST, OLLAMA_MODEL

_client = Client(host=OLLAMA_HOST)


def chat(prompt: str, system: str = "You are a helpful assistant.") -> str:
    resp = _client.chat(
        model=OLLAMA_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        options={"temperature": 0.2},
    )
    return resp["message"]["content"].strip()
