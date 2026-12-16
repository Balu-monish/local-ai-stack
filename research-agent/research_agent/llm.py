"""Thin wrapper around Ollama's chat API that enforces the context budget and logs every call."""

import json
import time

import httpx

from .config import Config


class ContextOverflow(RuntimeError):
    pass


class LLM:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.client = httpx.Client(timeout=900)
        self.usage: list[dict] = []
        self.last_error = ""

    @staticmethod
    def _think_setting(model: str):
        # gpt-oss always reasons; Ollama takes a level for it. Qwen's thinking is switched off
        # for note-taking because it costs time and context without improving extraction.
        return "medium" if model.startswith("gpt-oss") else False

    def chat(self, stage: str, model: str, system: str, user: str,
             schema: dict | None = None, max_tokens: int = 2048):
        est_prompt = (len(system) + len(user)) // 4 + 50
        if est_prompt + max_tokens > self.cfg.num_ctx:
            raise ContextOverflow(
                f"{stage}: ~{est_prompt} prompt tokens + {max_tokens} output > {self.cfg.num_ctx}")

        body = {
            "model": model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "stream": False,
            "think": self._think_setting(model),
            "options": {"num_ctx": self.cfg.num_ctx, "num_predict": max_tokens, "temperature": 0.2},
        }
        if schema:
            body["format"] = schema
        if model.startswith("gpt-oss"):
            # gpt-oss holds ~14 GB of RAM; free it soon after the report instead of after
            # OLLAMA_KEEP_ALIVE (30m), which is meant for the chat model
            body["keep_alive"] = "2m"

        t0 = time.time()
        data = None
        for attempt in range(1, 4):
            r = self.client.post(f"{self.cfg.ollama_url}/api/chat", json=body)
            if r.status_code == 200:
                data = r.json()
                break
            # Ollama occasionally fails mid-generation (seen with JSON-constrained output);
            # retry with a slightly different temperature so it doesn't take the same path.
            self.last_error = f"{stage}: HTTP {r.status_code} (attempt {attempt}): {r.text[:300]}"
            body["options"]["temperature"] = 0.2 + 0.2 * attempt
        if data is None:
            raise RuntimeError(self.last_error)
        content = data["message"]["content"]

        record = {
            "stage": stage,
            "attempts": attempt,
            "model": model,
            "prompt_tokens": data.get("prompt_eval_count", 0),
            "output_tokens": data.get("eval_count", 0),
            "seconds": round(time.time() - t0, 1),
            "done_reason": data.get("done_reason"),
        }
        record["total_tokens"] = record["prompt_tokens"] + record["output_tokens"]
        record["within_context"] = record["total_tokens"] <= self.cfg.num_ctx
        self.usage.append(record)

        if record["done_reason"] == "length":
            raise ContextOverflow(f"{stage}: output was cut off at {max_tokens} tokens")

        if schema:
            return json.loads(content)
        return content.strip()

    def embed(self, stage: str, texts: list[str], prefix: str = "clustering: ") -> list[list[float]]:
        """Embedding vectors (unit length) for short texts. nomic-embed-text expects a task prefix."""
        t0, vecs, tokens = time.time(), [], 0
        for i in range(0, len(texts), 64):
            r = self.client.post(f"{self.cfg.ollama_url}/api/embed", json={
                "model": self.cfg.embed_model, "input": [prefix + t for t in texts[i:i + 64]]})
            r.raise_for_status()
            data = r.json()
            vecs += data["embeddings"]
            tokens = max(tokens, data.get("prompt_eval_count", 0))
        self.usage.append({"stage": stage, "attempts": 1, "model": self.cfg.embed_model,
                           # batches of short texts, not one context: kept out of the largest-call figure
                           "prompt_tokens": tokens, "output_tokens": 0, "total_tokens": 0,
                           "seconds": round(time.time() - t0, 1), "done_reason": "embed",
                           "within_context": True, "texts": len(texts)})
        return [unit(v) for v in vecs]


def unit(v: list[float]) -> list[float]:
    s = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / s for x in v]
