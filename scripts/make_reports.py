"""Manifest'lerden insan-okur pilot raporlari uretir (reports/)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evren_toolkit.config import settings
from evren_toolkit import credits

REPORTS = Path(__file__).resolve().parent.parent / "reports"
REPORTS.mkdir(parents=True, exist_ok=True)


def text_report() -> str:
    ds = settings.dataset_dir("text-mevzuat-tr")
    mf = ds / "manifest.json"
    if not mf.exists():
        return "Metin manifest bulunamadı."
    m = json.loads(mf.read_text(encoding="utf-8"))
    q = m["quality"]
    est = credits.estimate(m["kept"], labelled=True, published=True)
    lines = [
        "# Pilot — Türk mevzuatı madde korpusu", "",
        f"- **Kaynak:** {m['source']}",
        f"- **Lisans:** {m['license']}",
        f"- **Madde sayısı:** {m['kept']:,}".replace(",", "."),
        f"- **Duplikat:** {q['duplicates']}",
        f"- **Türkçe oranı:** {q['turkish_ratio']:.0%}",
        f"- **Ortalama uzunluk:** {q['avg_chars']:.1f} karakter",
        f"- **PII bulgusu:** {q['privacy'] or 'yok'}",
        f"- **Split:** {m['split_summary']} (train/val/test)",
        f"- **ZIP:** `{settings.exports}` içinde", "",
        "## Sınıf dağılımı", "",
        "| Sınıf | Kayıt | Pay |", "|---|---|---|",
    ]
    total = sum(q["labels"].values()) or 1
    for k, v in q["labels"].items():
        lines.append(f"| {k} | {v} | {v/total:.1%} |")
    bal = q["class_balance"]
    lines += [
        "", f"**Dengesizlik oranı:** {bal.get('imbalance_ratio')}× "
        f"(eşik altı sınıflar: {', '.join(bal.get('imbalanced', [])) or 'yok'})", "",
        "## Kredi tahmini", "",
        f"- Toplam: **{est.total:.0f} CR** (günlük tavan {est.capped_total:.0f} CR)",
    ]
    for r in est.detail():
        lines.append(f"  - {r['description']}: {r['cr']:.0f} CR")
    lines += [
        "", "> Tahmindir. Gerçek kazanım platformun benzersizlik ve kalite kapısına bağlıdır;",
        "> platformdaki mevcut katalog girişsiz doğrulanamıyor.", "",
        "## Sınırlamalar",
        "", m.get("limitations", ""),
    ]
    return "\n".join(lines)


def image_report() -> str:
    ds = settings.dataset_dir("img-commons-tr-cuisine")
    mf = ds / "clean_manifest.json"
    if not mf.exists():
        return "Görsel manifest bulunamadı (pilot henüz tamamlanmadı)."
    m = json.loads(mf.read_text(encoding="utf-8"))
    q = m.get("quality", {})
    st = q.get("status", {})
    est = credits.estimate(st.get("keep", 0), labelled=False, published=True)
    lines = [
        "# Pilot — Türk mutfağı görsel sınıflandırma", "",
        f"- **Kaynak:** {m['source']}",
        f"- **Lisans:** {m['license']}",
        f"- **İndirilen:** {m.get('kept', 0)}",
        f"- **Durum:** " + ", ".join(f"{k}={v}" for k, v in st.items()),
        f"- **Duplikat:** {len(q.get('duplicates', []))}",
        f"- **Split sızıntısı:** {len(m.get('leakage', []))}",
        f"- **Split:** {m.get('split_summary')}",
        f"- **İndirme süresi:** {m.get('download_elapsed_s')} s", "",
        "## Kategori bazında indirme", "",
        "| Kategori | Listelenen | Lisanslı+uygun | İndirilen |", "|---|---|---|---|",
    ]
    for k, v in (m.get("download_stats") or {}).items():
        lines.append(f"| {k} | {v.get('listed', '-')} | {v.get('license_ok_confident', '-')} | {v.get('downloaded', '-')} |")
    bal = q.get("class_balance", {})
    lines += ["", "## Sınıf dengesi", "",
              f"- Dengesizlik oranı: {bal.get('imbalance_ratio')}×",
              f"- Eşik altı sınıflar: {', '.join(bal.get('imbalanced', [])) or 'yok'}", ""]
    lines += ["## Kredi tahmini", "", f"- Toplam: **{est.total:.0f} CR**"]
    for r in est.detail():
        lines.append(f"  - {r['description']}: {r['cr']:.0f} CR")
    lines += ["", "> Etiketler kategori üyeliği + başlık/açıklama anahtar kelimesinden türetildi.",
              "> Örneklemeli görsel doğrulama önerilir (NVIDIA anahtarı yoksa yerel inceleme)."]
    return "\n".join(lines)


if __name__ == "__main__":
    (REPORTS / "pilot_text.md").write_text(text_report(), encoding="utf-8")
    (REPORTS / "pilot_image.md").write_text(image_report(), encoding="utf-8")
    print("yazıldı:", REPORTS / "pilot_text.md", REPORTS / "pilot_image.md")
