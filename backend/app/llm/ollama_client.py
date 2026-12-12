import json

import httpx

from app.config import (
    OLLAMA_URL,
    MODEL_NAME,
    CONTEXT_LENGTH,
    MAX_OUTPUT_TOKENS,
    SYSTEM_PROMPT,
)


class OllamaClient:
    def __init__(self):
        self.base_url = OLLAMA_URL.rstrip("/")
        self.model = MODEL_NAME

    def build_payload(self, messages, stream=False):
        return {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                *messages
            ],
            "stream": stream,
            "options": {
                "num_ctx": CONTEXT_LENGTH,
                "num_predict": MAX_OUTPUT_TOKENS,
                "temperature": 0.2
            },
            "keep_alive": "5m"
        }

    async def health_check(self):
        async with httpx.AsyncClient(
            timeout=5.0
        ) as client:
            response = await client.get(
                f"{self.base_url}/api/tags"
            )

            response.raise_for_status()
            result = response.json()

        return [
            model.get("name", "")
            for model in result.get("models", [])
        ]

    async def chat(self, messages):
        payload = self.build_payload(
            messages,
            stream=False
        )

        timeout = httpx.Timeout(
            300.0,
            connect=10.0
        )

        async with httpx.AsyncClient(
            timeout=timeout
        ) as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json=payload
            )

            response.raise_for_status()
            data = response.json()

        generated_tokens = data.get("eval_count", 0)
        duration_ns = data.get("eval_duration", 0)

        duration_seconds = duration_ns / 1_000_000_000

        speed = (
            generated_tokens / duration_seconds
            if duration_seconds > 0
            else 0
        )

        return {
            "model": data.get("model", self.model),
            "content": data["message"]["content"],
            "prompt_tokens": data.get(
                "prompt_eval_count", 0
            ),
            "generated_tokens": generated_tokens,
            "tokens_per_second": round(speed, 2)
        }

    async def stream_chat(self, messages):
        payload = self.build_payload(
            messages,
            stream=True
        )

        timeout = httpx.Timeout(
            connect=10.0,
            read=300.0,
            write=30.0,
            pool=10.0
        )

        async with httpx.AsyncClient(
            timeout=timeout
        ) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=payload
            ) as response:
                response.raise_for_status()

                async for line in response.aiter_lines():
                    if not line:
                        continue

                    data = json.loads(line)

                    if "error" in data:
                        yield json.dumps({
                            "type": "error",
                            "message": data["error"]
                        }) + "\n"
                        return

                    content = data.get(
                        "message", {}
                    ).get("content", "")

                    if content:
                        yield json.dumps({
                            "type": "token",
                            "content": content
                        }) + "\n"

                    if data.get("done", False):
                        tokens = data.get("eval_count", 0)
                        duration = (
                            data.get("eval_duration", 0)
                            / 1_000_000_000
                        )

                        speed = (
                            tokens / duration
                            if duration > 0
                            else 0
                        )

                        yield json.dumps({
                            "type": "done",
                            "generated_tokens": tokens,
                            "tokens_per_second": round(
                                speed, 2
                            )
                        }) + "\n"
                        return