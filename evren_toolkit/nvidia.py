"""NVIDIA Developer API istemcisi (opsiyonel).

Tasarim ilkeleri:
  * Yerel islem yeterliyse API cagrilmaz (varsayilan kapali, acik secim gerekir).
  * Her istek icerik hash'i ile onbelleklenir; ayni metin iki kez gonderilmez.
  * Gunluk cagri butcesi ve rate-limit'e saygi; üstel geri cekilme.
  * Anahtar yalnizca ortam degiskeninden (NVIDIA_API_KEY) okunur, loglanmaz.
  * Model kimlikleri canli /models ucuyla dogrulanir.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

import requests

from .config import settings
from .db import Store

VERIFIED_MODELS = {
    "minimaxai/minimax-m3.1-flash": "ana model (hizli, metin)",
    "mistralai/mistral-large-4-1t-a52b": "alternatif (daha buyuk)",
    "nvidia/nemotron-3.5-embed-8b": "embedding (anlamsal kopya)",
    "nvidia/nemotron-3.5-content-safety": "icerik guvenligi siniflandirmasi",
    "fastino/gliner2-pii": "PII tespiti (opsiyonel)",
}


class NoKey(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Client:
    store: Store
    model: str = settings.nvidia_model
    daily_call_budget: int = 300
    cache_ttl: int = 60 * 60 * 24 * 30

    @property
    def key(self) -> str:
        if not settings.nvidia_api_key:
            raise NoKey("NVIDIA_API_KEY tanimli degil; AI adimlari yerel yontemlerle calisir.")
        return settings.nvidia_api_key

    @property
    def available(self) -> bool:
        return bool(settings.nvidia_api_key)

    def _calls_today(self) -> int:
        return int(self.store.api_stats(24).get("calls") or 0)

    def verify_models(self) -> dict:
        r = requests.get(f"{settings.nvidia_base_url}/models", timeout=settings.request_timeout)
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
        return {mid: (mid in ids) for mid in VERIFIED_MODELS}

    def _post(self, path: str, payload: dict, purpose: str, retries: int = 3) -> dict:
        if self._calls_today() >= self.daily_call_budget:
            raise BudgetExceeded(f"Gunluk NVIDIA cagri butcesi ({self.daily_call_budget}) doldu")
        key = hashlib.sha256((self.model + json.dumps(payload, sort_keys=True)).encode()).hexdigest()
        cached = self.store.cache_get(key)
        if cached is not None:
            return {**cached, "_cached": True}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        last = None
        for attempt in range(retries):
            try:
                r = requests.post(f"{settings.nvidia_base_url}{path}", headers=headers,
                                  json=payload, timeout=settings.request_timeout)
                if r.status_code == 429:
                    time.sleep(2 ** attempt * 2)
                    continue
                r.raise_for_status()
                data = r.json()
                usage = data.get("usage") or {}
                self.store.log_api(payload.get("model", self.model), purpose, True, usage)
                self.store.cache_put(key, data)
                return {**data, "_cached": False}
            except Exception as e:
                last = e
                time.sleep(1.5 * (attempt + 1))
        self.store.log_api(payload.get("model", self.model), purpose, False, note=str(last)[:200])
        raise RuntimeError(f"NVIDIA API hatasi: {last}")

    # ------------------------------------------------------------------ gorevler

    def chat(self, system: str, user: str, purpose: str, temperature: float = 0.0,
             max_tokens: int = 512) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        data = self._post("/chat/completions", payload, purpose)
        content = data["choices"][0]["message"]["content"]
        return {"content": content, "cached": data.get("_cached", False), "usage": data.get("usage", {})}

    def classify(self, text: str, labels: list[str], purpose: str = "classify") -> dict:
        system = ("Sen bir veri kalite denetcisisin. Yalnizca verilen etiketlerden BIRINI dondur. "
                  "Gerekceyi tek cumleyle yaz. Cikti: JSON {\"label\": ..., \"confidence\": 0-1, \"reason\": ...}")
        user = f"Etiketler: {', '.join(labels)}\n\nMetin:\n{text[:4000]}"
        res = self.chat(system, user, purpose, max_tokens=200)
        try:
            parsed = json.loads(_extract_json(res["content"]))
        except Exception:
            parsed = {"label": None, "confidence": 0.0, "reason": res["content"][:200]}
        parsed.update({"cached": res["cached"], "usage": res["usage"]})
        return parsed

    def quality_score(self, text: str, purpose: str = "quality") -> dict:
        system = ('Veri seti kalite degerlendirmesi yap. JSON dondur: '
                  '{"score":0-1,"fluency":0-1,"informativeness":0-1,"labels_ok":true/false,"issues":[...]}')
        res = self.chat(system, text[:6000], purpose, max_tokens=300)
        try:
            parsed = json.loads(_extract_json(res["content"]))
        except Exception:
            parsed = {"score": None, "issues": ["ayristirilamadi"], "raw": res["content"][:200]}
        parsed["cached"] = res["cached"]
        return parsed

    def embed(self, texts: list[str], model: str = "nvidia/nemotron-3.5-embed-8b") -> list[list[float]]:
        payload = {"model": model, "input": texts, "input_type": "passage"}
        data = self._post("/embeddings", payload, "embed")
        return [d["embedding"] for d in data["data"]]

    def semantic_duplicates(self, texts: list[str], threshold: float = 0.93,
                            max_pairs: int = 2000) -> list[dict]:
        """Embedding ile anlamsal kopya tespiti. Yerel MinHash yetmediginde kullanilir.
        Kucuk setler icin O(n^2) kosinus; buyuk setlerde ornekleme onerilir."""
        if len(texts) < 2:
            return []
        try:
            vecs = self.embed(texts[:512])
        except Exception:
            return []
        import math
        def cos(a, b):
            dot = sum(x * y for x, y in zip(a, b))
            na = math.sqrt(sum(x * x for x in a)) or 1
            nb = math.sqrt(sum(y * y for y in b)) or 1
            return dot / (na * nb)
        out = []
        for i in range(len(vecs)):
            for j in range(i + 1, len(vecs)):
                if len(out) >= max_pairs:
                    return out
                s = cos(vecs[i], vecs[j])
                if s >= threshold:
                    out.append({"i": i, "j": j, "similarity": round(s, 4)})
        return out


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start:end + 1]
    return text
