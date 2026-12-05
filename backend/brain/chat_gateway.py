"""JSON completions shared by the scene classifier and the intent router."""
import json
import re

import httpx

from ..config import Settings


async def chat_object(client: httpx.AsyncClient, settings: Settings, model: str, messages: list[dict]) -> dict:
    url = settings.LLM_API_BASE.rstrip("/") + "/chat/completions"
    headers = {"Authorization": "Bearer " + settings.LLM_API_KEY.get_secret_value()}
    body = {"model": model, "temperature": 0, "messages": messages}
    response = await client.post(url, headers=headers, json={**body, "response_format": {"type": "json_object"}})
    if response.status_code == 400:
        response = await client.post(url, headers=headers, json=body)
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    # raw_decode handles nested objects, escaped quotes and braces inside JSON strings.
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", content):
        try:
            obj, _ = decoder.raw_decode(content, start.start())
        except json.JSONDecodeError:
            continue
        return obj
    raise ValueError("网关回复缺少 JSON 对象")
