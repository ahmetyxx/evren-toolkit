"""EVREN platformu salt-okunur istemci (istege bagli).

Amac: yuklemeden once "bu veri seti platformda zaten var mi?" sorusuna dair sinyal almak.
Tasarim sinirlari:
  * Yalnizca GET istekleri. Yukleme/yayinlama/etiketleme YAPMAZ.
  * Yalnizca kullanici acikca `evren-check` komutunu calistirdiginda devreye girer.
  * Sonuc kesin benzersizlik kaniti degildir; arama yalnizca baslik/slug duzeyindedir.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from .config import settings

API = "https://api.ssyz.org.tr/api/v1"


@dataclass
class EvrenClient:
    timeout: int = 30

    @property
    def available(self) -> bool:
        return bool(settings.evren_api_key)

    def _get(self, path: str, params: dict | None = None) -> dict:
        headers = {"X-API-Key": settings.evren_api_key or "", "Accept": "application/json",
                   "User-Agent": settings.user_agent}
        r = requests.get(f"{API}{path}", headers=headers, params=params or {}, timeout=self.timeout)
        if r.status_code == 401:
            return {"error": "yetkisiz", "hint": "EVREN_API_KEY gecersiz veya suresi dolmus olabilir"}
        if r.status_code == 404:
            return {"error": "uc-bulunamadi", "path": path}
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            return {"raw": r.text[:500]}

    def my_datasets(self, limit: int = 100) -> dict:
        return self._get("/datasets", {"limit": limit})

    def stats(self) -> dict:
        return {"public_stats": self._public_stats()}

    @staticmethod
    def _public_stats() -> dict:
        r = requests.get(f"{API}/public/stats", timeout=20)
        return r.json() if r.ok else {}

    def check_uniqueness(self, query: str, limit: int = 20) -> dict:
        """Baslik benzerligi taramasi. Kesin benzersizlik kaniti degildir."""
        result = self.my_datasets(limit=min(limit, 200))
        if "error" in result:
            return {"query": query, "readable": False, **result,
                    "verdict": "Platform katalogu okunamadi; benzersizlik DOGRULANAMADI."}
        items = result.get("data") if isinstance(result, dict) else result
        items = items or result.get("items") or []
        q = query.lower()
        hits = []
        for d in items if isinstance(items, list) else []:
            name = str(d.get("name") or d.get("title") or d.get("slug") or "").lower()
            if q and (q in name or any(w in name for w in q.split())):
                hits.append({"name": d.get("name"), "slug": d.get("slug"),
                             "items": d.get("item_count") or d.get("data_items"),
                             "visibility": d.get("visibility")})
        return {
            "query": query,
            "readable": True,
            "scanned": len(items) if isinstance(items, list) else 0,
            "hits": hits[:20],
            "verdict": ("Yakin baslikli kayit bulundu; icerik ozdesligi ayrica incelenmeli."
                        if hits else "Erisilebilen katalogda baslik eslesmesi yok. "
                                     "Bu, platform genelinde benzersizlik KANITI DEGILDIR."),
            "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
