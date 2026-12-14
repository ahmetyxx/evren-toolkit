"""EVREN kredi kurallari (2026-12 itibariyla dogrulanmis) ve kazanc tahmini.

Kaynak: https://evren.ssyz.org.tr/pricing ve
https://api.ssyz.org.tr/api/v1/public/earning-rules (canli, herkese acik).
"""
from __future__ import annotations

from dataclasses import dataclass, field

# (esik, kredi) - "veri ekleme kilometre tasi" odulleri
UPLOAD_TIERS: list[tuple[int, float]] = [
    (100, 2.0),
    (500, 5.0),
    (1000, 15.0),
    (5000, 25.0),
    (10000, 40.0),
]
LABELED_IMPORT_BONUS = 8.0      # etiketli ZIP, gunluk 5 islem
DATASET_PUBLISH = 5.0           # public yayinlama, gunluk 3 islem
DAILY_LOGIN = 10.0
DAILY_CAP_EXCL_LOGIN = 100.0    # gunluk katki tavani (giris haric)

# Adil kullanim politikasi (pricing sayfasindaki 6 katman)
FAIR_USE = {
    "gunluk_tavan_cr": 100,
    "saatlik_etkinlik": 80,
    "gunluk_etkinlik": 400,
    "azalan_getiri": "50 etiketten sonra %70, 100'den sonra %40, 150'den sonra %10",
    "kalite_kapisi": "min 0.5 kalite skoru; honeypot dogrulugu %60 altinda 24 saat dondurma",
    "hesap_yasi": "sosyal etkinlikler icin min 7 gun; her TCKN icin tek hesap",
    "hiz_kontrolu": "etiketler arasi min 1.5 sn",
    "veri_kalitesi": "yuklenen veride min %80 cesitlilik; yayinlanmamis setler kilometre tasi saymaz",
}


@dataclass
class CreditEstimate:
    unique_items: int
    labelled: bool = False
    published: bool = True
    already_claimed: set[str] = field(default_factory=set)

    def detail(self) -> list[dict]:
        rows = []
        for threshold, cr in UPLOAD_TIERS:
            if self.unique_items >= threshold:
                slug = f"data-upload-{threshold//1000}k" if threshold >= 1000 else f"data-upload-{threshold}"
                rows.append({"rule": slug, "description": f"{threshold} benzersiz veri", "cr": cr,
                             "already_claimed": slug in self.already_claimed})
        if self.labelled:
            rows.append({"rule": "labeled-data-import",
                         "description": "Etiketli ZIP bonusu (>=50 etiket)",
                         "cr": LABELED_IMPORT_BONUS,
                         "already_claimed": "labeled-data-import" in self.already_claimed})
        if self.published:
            rows.append({"rule": "dataset-publish", "description": "Public veri seti yayinlama",
                         "cr": DATASET_PUBLISH, "already_claimed": "dataset-publish" in self.already_claimed})
        return rows

    @property
    def total(self) -> float:
        return sum(r["cr"] for r in self.detail() if not r["already_claimed"])

    @property
    def capped_total(self) -> float:
        return min(self.total, DAILY_CAP_EXCL_LOGIN)

    def as_dict(self) -> dict:
        return {
            "unique_items": self.unique_items,
            "items": self.detail(),
            "total_cr": round(self.total, 2),
            "capped_total_cr": round(self.capped_total, 2),
            "daily_cap_cr": DAILY_CAP_EXCL_LOGIN,
            "daily_login_cr": DAILY_LOGIN,
            "note": ("Tahmindir. Gercek kazanim; benzersizlik dogrulamasi, kalite kapisi, "
                     "gunluk islem limitleri ve platformda onceden bulunma durumuna baglidir. "
                     "Platformdaki benzersizlik onceden kesin dogrulanamaz."),
            "fair_use": FAIR_USE,
        }


def estimate(unique_items: int, labelled: bool = False, published: bool = True,
             already_claimed: set[str] | None = None) -> CreditEstimate:
    return CreditEstimate(unique_items, labelled, published, already_claimed or set())


def next_threshold(unique_items: int) -> tuple[int, float] | None:
    for threshold, cr in UPLOAD_TIERS:
        if unique_items < threshold:
            return threshold, cr
    return None
