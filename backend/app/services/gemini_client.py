import hashlib
import logging
import math
import re
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass
class GenerationResult:
    text: str
    provider_mode: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


def _local_deterministic_embedding(text: str, dim: int = 768) -> list[float]:
    """Deterministic signed feature-hashing embedding for offline/CI execution."""
    vec = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return vec

    features: list[str] = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i + 1]}")

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        idx = h % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


class GeminiClient:
    """Wrapper around Google Gemini API with timeouts, retries, and offline fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client: Any = None
        if self.settings.gemini_api_key:
            try:
                from google import genai  # type: ignore[import-untyped]

                self._client = genai.Client(api_key=self.settings.gemini_api_key)
            except Exception as exc:  # pragma: no cover
                logger.warning("Failed to initialize google-genai client, using local fallback: %s", exc)
                self._client = None

    @property
    def provider_mode(self) -> str:
        return "gemini" if self._client is not None else "local_fallback"

    def embed_text(self, text: str) -> list[float]:
        dim = self.settings.embedding_dim
        if self._client is None:
            return _local_deterministic_embedding(text, dim=dim)

        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                resp = self._client.models.embed_content(
                    model=self.settings.gemini_embed_model,
                    contents=text[:4000],
                )
                values = resp.embeddings[0].values
                return [float(v) for v in values[:dim]]
            except Exception as exc:
                if attempt >= self.settings.llm_max_retries:
                    logger.warning("Gemini embed failed after retries, falling back locally: %s", exc)
                    return _local_deterministic_embedding(text, dim=dim)
                time.sleep(0.3 * (attempt + 1))
        return _local_deterministic_embedding(text, dim=dim)

    def generate_text(
        self,
        system_instruction: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.2,
    ) -> GenerationResult:
        if self._client is None:
            in_tok = max(1, len((system_instruction + " " + user_prompt).split()))
            out_tok = max(1, len(fallback_text.split()))
            return GenerationResult(
                text=fallback_text,
                provider_mode="local_fallback",
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=0.0,
            )

        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                from google.genai import types  # type: ignore[import-untyped]

                resp = self._client.models.generate_content(
                    model=self.settings.gemini_chat_model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=temperature,
                    ),
                )
                text = (resp.text or "").strip() or fallback_text
                usage = getattr(resp, "usage_metadata", None)
                in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                # Conservative flash pricing estimate ($0.075/1M input, $0.30/1M output)
                cost = round((in_tok * 0.075 + out_tok * 0.30) / 1_000_000, 6)
                return GenerationResult(
                    text=text,
                    provider_mode="gemini",
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=cost,
                )
            except Exception as exc:
                if attempt >= self.settings.llm_max_retries:
                    logger.warning("Gemini generate failed after retries, using fallback: %s", exc)
                    break
                time.sleep(0.4 * (attempt + 1))

        return GenerationResult(
            text=fallback_text,
            provider_mode="local_fallback",
            input_tokens=max(1, len(user_prompt.split())),
            output_tokens=max(1, len(fallback_text.split())),
            estimated_cost_usd=0.0,
        )
