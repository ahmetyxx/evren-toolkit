"""Veri kaynagi kesfi, aday degerlendirmesi ve indirme saglayicilari.

Dogrulanmis kaynaklar (2026-12):
  * Wikimedia Commons API - dosya bazli lisans meta verisi (extmetadata) doner.
  * mevzuat.gov.tr - resmi mevzuat PDF'leri (FSEK m.31: resmi metinler eser sayilmaz).
  * Hugging Face Hub API - aday listeleme; lisanslar veri karti etiketinden okunur.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import settings
from .db import Store

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
HF_API = "https://huggingface.co/api"
POLITE_DELAY = 0.5   # istekler arasi bekleme (nazik istemci, 429 onleme)
THUMB_WIDTH = 1280   # indirilecek onizleme genisligi (orijinal yerine)

# ---------------------------------------------------------------- aday katalog

# Puanlama agirliklari (toplam 100)
WEIGHTS = {
    "license": 30,        # yeniden dagitim + egitim izni netligi
    "originality": 20,    # platformda/evrende benzerinin bulunma olasiligi (dusuk = iyi)
    "turkish": 15,        # Turkce baglam / yerel fayda
    "labels": 15,         # etiket kalitesi ve dogrulanabilirlik
    "benefit": 10,        # toplumsal/stratejik fayda
    "fitsize": 10,        # 1000-10000 hedefe uygunluk ve indirme maliyeti
}


@dataclass
class Candidate:
    id: str
    title: str
    kind: str                 # image | text
    source: str
    license: str
    license_ok: bool
    items: str
    classes: str
    label_format: str
    est_size: str
    scores: dict[str, float] = field(default_factory=dict)
    notes: str = ""
    verified: str = ""

    @property
    def total(self) -> float:
        return round(sum(self.scores.get(k, 0) * WEIGHTS[k] / 100 for k in WEIGHTS), 1)

    def as_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "kind": self.kind, "source": self.source,
            "license": self.license, "license_ok": self.license_ok, "items": self.items,
            "classes": self.classes, "label_format": self.label_format, "est_size": self.est_size,
            "scores": self.scores, "score_100": self.total, "notes": self.notes, "verified": self.verified,
        }


CANDIDATES: list[Candidate] = [
    Candidate(
        id="commons-turkish-cuisine",
        title="Turk mutfagi gorsel siniflandirma (Wikimedia Commons)",
        kind="image", source="Wikimedia Commons API",
        license="Dosya bazli: CC0 / Public domain / CC BY / CC BY-SA (NC ve ND dislanir)",
        license_ok=True,
        items="~1000 secilmis fotograf (kategori basina 60-120)",
        classes="12 sinif: baklava, borek, dolma, sarma, kebap, lahmacun, manti, pide, simit, turk kahvesi, cay, meze",
        label_format="Sinif klasoru (EVREN: sinif klasorleri / siniflandirma)",
        est_size="~250-400 MB (kucultulmus JPEG)",
        scores={"license": 90, "originality": 75, "turkish": 95, "labels": 70, "benefit": 65, "fitsize": 95},
        notes="Etiketler kategori uyeliginden gelir; kategori gurultusu icin pHash + cozunurluk + "
              "bulaniklik temizligi ve NVIDIA ile orneklemeli dogrulama onerilir.",
        verified="Commons API'de categoryinfo + extmetadata alanlari canli test edildi (2026-12-06).",
    ),
    Candidate(
        id="mevzuat-tr",
        title="Turk mevzuati madde korpusu (resmi metin)",
        kind="text", source="mevzuat.gov.tr resmi PDF'ler",
        license="Resmi metin - FSEK m.31 uyarinca eser sayilmaz; atif dosyasi yine de uretilir",
        license_ok=True,
        items="~2000-6000 madde (secili kanunlar)",
        classes="Konu etiketi: ceza, medeni, borclar, ticaret, is, anayasa, idare, usul",
        label_format="JSONL/CSV: text + labels (| ile) + meta; EVREN kayit tablosu",
        est_size="~5-15 MB",
        scores={"license": 100, "originality": 85, "turkish": 100, "labels": 75, "benefit": 90, "fitsize": 100},
        notes="Hukuki RAG ve Turkce uzun baglam icin gercek, dogrulanabilir kaynak. Uretilmis soru-cevap "
              "eklenirse 'yapay zeka ile zenginlestirilmis' olarak isaretlenmelidir.",
        verified="5 kanun PDF'i indirildi (HTTP 200, application/pdf) ve pypdf ile metin cikarimi test edildi.",
    ),
    Candidate(
        id="hf-turkish-tool-calling-10k",
        title="Turkce tool calling (atasoglu, MIT)",
        kind="text", source="Hugging Face",
        license="MIT",
        license_ok=True,
        items="10K-100K",
        classes="fonksiyon cagrisi / argumanlar",
        label_format="JSONL (messages + tools)",
        est_size="~20-50 MB",
        scores={"license": 100, "originality": 45, "turkish": 90, "labels": 80, "benefit": 80, "fitsize": 100},
        notes="Degerli ama Hugging Face'te herkese acik; EVREN'de ayni/benzer kopya bulunma riski yuksek. "
              "Yeniden paketleme yerine yalnizca dogrulama/duzeltme katkisi dusunulmeli.",
        verified="HF API ile lisans=mit, boyut=10K<n<100K dogrulandi.",
    ),
    Candidate(
        id="hf-turkish-instructions",
        title="Turkce talimat setleri (merve/turkish_instructions, Apache-2.0)",
        kind="text", source="Hugging Face",
        license="Apache-2.0",
        license_ok=True,
        items="10K-100K",
        classes="genel talimat",
        label_format="JSONL (instruction/input/output)",
        est_size="~30-60 MB",
        scores={"license": 100, "originality": 25, "turkish": 90, "labels": 55, "benefit": 55, "fitsize": 95},
        notes="Buyuk olcude ceviri/ALPACA turevi. Yeniden yukleme ozgun katki sayilmaz; kacinilir.",
        verified="HF API ile lisans=apache-2.0 dogrulandi.",
    ),
    Candidate(
        id="roboflow-pothole",
        title="Yol hasari / cukur tespiti (Roboflow, MIT/OpenRAIL)",
        kind="image", source="Roboflow Universe",
        license="MIT / OpenRAIL (veri setine gore degisir)",
        license_ok=False,
        items="<1K",
        classes="pothole",
        label_format="YOLO bbox",
        est_size="~50-200 MB",
        scores={"license": 55, "originality": 50, "turkish": 60, "labels": 85, "benefit": 75, "fitsize": 60},
        notes="Ornek sayisi 1000 hedefi icin sinirda; lisans veri seti bazinda elle dogrulanmali.",
        verified="HF aynasi lisanslari kontrol edildi; Roboflow indirme icin API anahtari gerekebilir.",
    ),
]

SCORING_CRITERIA = {
    "license": "Yeniden dagitim ve model egitimine izin veren, ticari kullanimi engellemeyen lisans",
    "originality": "Platformda/benzer kullanimda kopya bulunma olasiliginin dusuklugu",
    "turkish": "Turkce dil/yerel baglam ve Turkiye'ye ozgu icerik",
    "labels": "Etiketlerin dogrulanabilirligi ve format uyumu",
    "benefit": "Toplumsal/stratejik fayda (guvenlik, saglik, hukuk, kulturel miras)",
    "fitsize": "1000/5000/10000 hedeflerine uygunluk, indirme ve isleme maliyeti",
}


def ranked_candidates(kind: str | None = None) -> list[dict]:
    rows = [c for c in CANDIDATES if kind is None or c.kind == kind]
    rows.sort(key=lambda c: c.total, reverse=True)
    return [r.as_dict() for r in rows]


# ---------------------------------------------------------------- indirme altyapisi

def _session(retries: bool = True) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": settings.user_agent,
                      "Accept-Encoding": "identity",
                      "Accept": "application/json"})
    if retries:
        retry = Retry(
            total=4,
            connect=2,
            read=2,
            backoff_factor=1.0,
            status_forcelist=[500, 502, 503, 504],
            respect_retry_after_header=False,   # 429'u kendimiz, sinirli sekilde ele aliyoruz
            allowed_methods=["GET"],
            raise_on_status=False,
        )
    else:
        retry = Retry(total=0)
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=8)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


def _download_session() -> requests.Session:
    """Indirme icin: otomatik retry yok, boylece Retry-After ile dakikalarca beklemeyiz."""
    return _session(retries=False)


# Wikimedia upload/thumb sunuculari agresif hiz siniri uyguluyor. Tum indirmeler
# tek bir global sayaçtan gecer: ayni anda en fazla `_DL_CONCURRENCY` istek ve
# istek baslangiclari arasinda en az `_DL_INTERVAL` saniye olur.
_DL_LOCK = threading.Lock()
_DL_SEM = threading.Semaphore(3)
_DL_LAST = 0.0
_DL_INTERVAL = 0.35


def _polite_gate() -> None:
    global _DL_LAST
    with _DL_LOCK:
        now = time.monotonic()
        wait = _DL_INTERVAL - (now - _DL_LAST)
        if wait > 0:
            time.sleep(wait)
        _DL_LAST = time.monotonic()


def download_resumable(url: str, target: Path, dataset_id: str, store: Store,
                       expected_bytes: int | None = None, max_mb: int | None = None,
                       max_wait_s: int = 45) -> Path:
    """Range destekli, kesintiden devam eden indirme. Diskte kalan .part dosyasi surdurulur.

    429 alindiginda en fazla `max_wait_s` beklenir; bu sure asilirsa dosya atlanir
    (tum kosuyu kilitlememek icin). Basarisizlik istisna olarak yukari tasinir.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    # Devam edilecek boyut YALNIZCA diskteki .part dosyasindan okunur.
    # DB'deki sayac yalnizca bilgi amaclidir; yarim kalan bir kayittan devam etmek
    # eksik/bozuk dosya uretir (Onceki hatanin kaynagi buydu).
    done = part.stat().st_size if part.exists() else 0
    if target.exists() and target.stat().st_size > 0:
        if (expected_bytes is None) or (target.stat().st_size == expected_bytes):
            return target
        target.unlink()  # eksik/bozuk hedef: yeniden indir
    if part.exists() and expected_bytes and part.stat().st_size > expected_bytes:
        part.unlink()  # bozuk/devam eden dosya

    if max_mb and expected_bytes and expected_bytes > max_mb * 1024 * 1024:
        raise ValueError(f"Dosya {expected_bytes/1e6:.1f} MB, EVREN siniri {max_mb} MB asiliyor: {url}")

    need = (expected_bytes - done) if expected_bytes else 0
    if need > 0:
        settings.require_free_space(need)

    headers = {}
    if done:
        headers["Range"] = f"bytes={done}-"
    last_err: Exception | None = None
    for attempt in range(settings.download_retries):
        try:
            _polite_gate()
            with _DL_SEM, _download_session() as s, s.get(
                    url, headers=headers, stream=True, timeout=(10, 25)) as r:
                if r.status_code == 416:  # zaten tam
                    if part.exists():
                        part.replace(target)
                    return target
                if r.status_code in (429, 403):
                    # Hiz siniri: uzun beklemek tum kosuyu kilitler. Kisa bekle, sonra birak.
                    wait = min(float(r.headers.get("retry-after") or 2), 8)
                    time.sleep(wait)
                    last_err = RuntimeError(f"{r.status_code} hiz siniri")
                    continue
                r.raise_for_status()
                total = expected_bytes
                if "content-length" in r.headers:
                    total = done + int(r.headers["content-length"])
                mode = "ab" if done and r.status_code == 206 else "wb"
                if mode == "wb":
                    done = 0
                with open(part, mode) as f:
                    for chunk in r.iter_content(1024 * 256):
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if done % (1024 * 1024 * 4) < len(chunk):
                            store.set_download_state(dataset_id, url, str(target), bytes_done=done,
                                                     bytes_total=total, status="running")
                if total and done < total:
                    raise IOError(f"eksik indirme: {done}/{total}")
                part.replace(target)
                store.set_download_state(dataset_id, url, str(target), bytes_done=done,
                                         bytes_total=total, status="done")
                return target
        except Exception as e:  # ag hatasi, 5xx, timeout
            last_err = e
            store.set_download_state(dataset_id, url, str(target), bytes_done=done,
                                     bytes_total=expected_bytes, status="retry")
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Indirme basarisiz: {url} ({last_err})")


# ---------------------------------------------------------------- Wikimedia Commons

COMMONS_LICENSE_ALLOW = re.compile(
    r"^(cc0|public domain|pd|cc by(?!-nc)(?!-nd)[ -]?\d(\.\d)?|cc by-sa[ -]?\d(\.\d)?)",
    re.IGNORECASE,
)
COMMONS_LICENSE_DENY = re.compile(r"(-nc|-nd|fair use|non[- ]free|copyright)", re.IGNORECASE)
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}


def commons_category_files(category: str, depth: int = 1, limit: int = 400,
                           session: requests.Session | None = None) -> list[tuple[str, str]]:
    """Kategori agacindan (alt kategoriler dahil) dosya basliklarini toplar.
    Doner: [(dosya_basligi, sinif_kategori_adi)]
    """
    s = session or _session()
    out: list[tuple[str, str]] = []
    queue = [(category, 0)]
    seen: set[str] = set()
    while queue and len(out) < limit:
        cat, level = queue.pop(0)
        if cat in seen:
            continue
        seen.add(cat)
        cont: dict = {}
        while len(out) < limit:
            params = {"action": "query", "format": "json", "list": "categorymembers",
                      "cmtitle": cat, "cmlimit": "500", "maxlag": "5", **cont}
            r = s.get(COMMONS_API, params=params, timeout=settings.request_timeout)
            if r.status_code == 429:
                time.sleep(float(r.headers.get("retry-after", 10)))
                continue
            r.raise_for_status()
            data = r.json()
            if data.get("error", {}).get("code") == "maxlag":
                time.sleep(5)
                continue
            for m in data.get("query", {}).get("categorymembers", []):
                title, ns = m.get("title", ""), m.get("ns")
                if ns == 14 and level < depth:
                    queue.append((title, level + 1))
                elif ns == 6:
                    out.append((title, category))
                    if len(out) >= limit:
                        break
            if "continue" in data:
                cont = data["continue"]
            else:
                break
            time.sleep(POLITE_DELAY)
    return out


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value or "").strip()


def commons_imageinfo(titles: Iterable[str], session: requests.Session | None = None) -> list[dict]:
    s = session or _session()
    titles = [t for t in titles if t]
    rows: list[dict] = []
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        params = {"action": "query", "format": "json", "prop": "imageinfo",
                  "iiprop": "url|size|mime|extmetadata", "titles": "|".join(batch), "maxlag": "5",
                  "iiurlwidth": str(THUMB_WIDTH)}
        r = s.get(COMMONS_API, params=params, timeout=settings.request_timeout)
        if r.status_code == 429:
            time.sleep(float(r.headers.get("retry-after", 15)))
            r = s.get(COMMONS_API, params=params, timeout=settings.request_timeout)
        if r.status_code != 200:
            # toplu istek basarisizsa tek tek dene (kucuk hacim)
            for t in batch:
                r1 = s.get(COMMONS_API, params={**params, "titles": t}, timeout=settings.request_timeout)
                if r1.status_code == 200:
                    rows.extend(_parse_imageinfo(r1.json()))
                time.sleep(POLITE_DELAY)
            continue
        rows.extend(_parse_imageinfo(r.json()))
        time.sleep(POLITE_DELAY)
    return rows


def _strip_tracking(url: str | None) -> str | None:
    """Commons API bazen URL'e utm_* parametreleri ekler; bunlar onbellegi bozar."""
    if not url:
        return url
    return url.split("?utm_")[0].split("&utm_")[0]


def _parse_imageinfo(data: dict) -> list[dict]:
    rows: list[dict] = []
    for page in data.get("query", {}).get("pages", {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        em = info.get("extmetadata") or {}
        license_name = _strip_html((em.get("LicenseShortName") or {}).get("value", ""))
        rows.append({
            "title": page.get("title"),
            "url": _strip_tracking(info.get("url")),
            "thumb_url": _strip_tracking(info.get("thumburl")) or _strip_tracking(info.get("url")),
            "width": info.get("width"),
            "height": info.get("height"),
            "mime": info.get("mime"),
            "license": license_name,
            "artist": _strip_html((em.get("Artist") or {}).get("value", ""))[:300],
            "credit": _strip_html((em.get("Credit") or {}).get("value", ""))[:300],
            "description": _strip_html((em.get("ImageDescription") or {}).get("value", ""))[:500],
            "page_url": info.get("descriptionurl"),
            "license_url": _strip_html((em.get("LicenseUrl") or {}).get("value", "")),
            "usage_terms": _strip_html((em.get("UsageTerms") or {}).get("value", "")),
        })
    return rows


def license_allowed(name: str) -> bool:
    if not name:
        return False
    if COMMONS_LICENSE_DENY.search(name):
        return False
    return bool(COMMONS_LICENSE_ALLOW.search(name.strip()))


def commons_manifest(category: str, depth: int = 1, limit: int = 1200,
                     session: requests.Session | None = None,
                     keywords: list[str] | None = None,
                     label: str | None = None) -> list[dict]:
    """Kategori dosyalarini + lisans meta verisini toplar.

    keywords verilirse baslik/aciklama eslesmesi `label_confident` olarak isaretlenir.
    `label` verilirse sinif adi bu deger olur (aksi halde kategori adi).
    """
    s = session or _session()
    files = commons_category_files(category, depth=depth, limit=limit, session=s)
    infos = commons_imageinfo([t for t, _ in files], session=s)
    label_map = {t: c for t, c in files}
    tokens = [k.lower() for k in (keywords or [])]
    rows = []
    for info in infos:
        info["category_label"] = label or label_map.get(info["title"], category)
        info["license_ok"] = license_allowed(info.get("license", ""))
        ext = Path((info.get("url") or "").split("?")[0]).suffix.lower()
        info["is_photo"] = (info.get("mime") or "").startswith("image/") and ext in IMAGE_EXT
        hay = ((info.get("title") or "") + " " + (info.get("description") or "")).lower()
        info["label_confident"] = (not tokens) or any(t in hay for t in tokens)
        rows.append(info)
    return rows


def preferred_download_url(row: dict, width: int = THUMB_WIDTH) -> str:
    """En verimli indirme adresini secer.

    * thumb.wikimedia.org URL'i varsa onu kullan (1280px onizleme).
    * Yoksa (kucuk orijinaller) Special:FilePath?width= ile olceklendirilmis
      surumu iste; boylece orijinal (bazen 40 MB) dosyayi indirmeyiz.
    """
    thumb = _strip_tracking(row.get("thumb_url"))
    if thumb and "thumb.wikimedia.org" in thumb:
        return thumb
    title = (row.get("title") or "").replace("File:", "")
    if title:
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(title)}?width={width}"
    return thumb or row["url"]


def download_commons(rows: list[dict], dataset_id: str, label_dir: Path, store: Store,
                     per_class: int = 120, max_px: int = 1280, quality: int = 88,
                     require_confident: bool = True, workers: int = 3) -> list[dict]:
    """Lisansli, fotograf olan dosyalari indirir; JPEG olarak yeniden boyutlandirir.

    Onizleme URL'i kullanilir; es zamanli indirme icin global hiz kapisi vardir.
    Lisans/atıf bilgisi her satirda korunur (ATTRIBUTION.md icin).
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from PIL import Image, ImageOps

    counts: dict[str, int] = {}
    tasks: list[dict] = []
    seen_targets: set[str] = set()
    for row in rows:
        # Sinif klasoru: acik etiket > kategori slug
        raw_label = row.get("label_override") or Path(row["category_label"]).name.replace("Category:", "")
        label = slugify(raw_label)
        if counts.get(label, 0) >= per_class:
            continue
        if not row.get("license_ok") or not row.get("is_photo") or not row.get("url"):
            continue
        if require_confident and not row.get("label_confident", True):
            continue
        url = preferred_download_url(row, max_px)
        target = label_dir / label / (hashlib.sha256(url.encode()).hexdigest()[:16] + ".jpg")
        key = str(target)
        if key in seen_targets:
            continue  # ayni dosya birden cok alt kategoride listelenmis olabilir
        seen_targets.add(key)
        counts[label] = counts.get(label, 0) + 1
        tasks.append({"row": row, "url": url, "target": target, "label": label})

    def _one(task: dict) -> dict | None:
        row, url, target = task["row"], task["url"], task["target"]
        part_target = target.with_suffix(".orig.jpg")
        try:
            raw = download_resumable(url, part_target, dataset_id, store, max_mb=settings.max_file_mb)
            with Image.open(raw) as im:
                im = ImageOps.exif_transpose(im)
                im.load()  # bozuk/kesik dosyayi burada yakala
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                if max(im.size) > max_px:
                    im.thumbnail((max_px, max_px), Image.LANCZOS)
                im.save(target, "JPEG", quality=quality, optimize=True)
            part_target.unlink(missing_ok=True)
        except Exception as e:
            try:
                part_target.unlink(missing_ok=True)
            except OSError:
                pass
            store.upsert_asset(dataset_id, str(target), status="reject", reasons=[f"download:{type(e).__name__}"])
            return None
        return {**row, "local_path": str(target), "bytes": target.stat().st_size, "label": task["label"]}

    kept: list[dict] = []
    if workers <= 1:
        for t in tasks:
            r = _one(t)
            if r:
                kept.append(r)
        return kept
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_one, t) for t in tasks]
        for f in as_completed(futures):
            r = f.result()
            if r:
                kept.append(r)
    return kept


# ---------------------------------------------------------------- Mevzuat

LAW_SEEDS = [
    # (mevzuat_no, ad, tur, tertip)
    (2709, "Türkiye Cumhuriyeti Anayasası", 1, 5),
    (5237, "Türk Ceza Kanunu", 1, 5),
    (5271, "Ceza Muhakemesi Kanunu", 1, 5),
    (4721, "Türk Medeni Kanunu", 1, 5),
    (6098, "Türk Borçlar Kanunu", 1, 5),
    (6102, "Türk Ticaret Kanunu", 1, 5),
    (4857, "İş Kanunu", 1, 5),
    (634, "Kat Mülkiyeti Kanunu", 1, 5),
    (657, "Devlet Memurları Kanunu", 1, 5),
]

TOPIC_BY_LAW = {
    2709: "anayasa", 5237: "ceza", 5271: "ceza_usul", 4721: "medeni", 6098: "borclar",
    6102: "ticaret", 4857: "is", 634: "kat_mulkiyeti", 657: "kamu_personel",
}

MEVZUAT_PDF = "https://www.mevzuat.gov.tr/MevzuatMetin/{tur}.{tertip}.{no}.pdf"


def fetch_mevzuat_laws(dataset_id: str, store: Store, laws: list[tuple[int, str, int, int]] | None = None,
                       cache_dir: Path | None = None) -> list[dict]:
    laws = laws or LAW_SEEDS
    cache_dir = cache_dir or (settings.cache / "mevzuat")
    cache_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    for no, name, tur, tertip in laws:
        url = MEVZUAT_PDF.format(tur=tur, tertip=tertip, no=no)
        pdf_path = cache_dir / f"{no}.pdf"
        try:
            if not pdf_path.exists():
                download_resumable(url, pdf_path, dataset_id, store)
            text = extract_pdf_text(pdf_path)
        except Exception as e:
            # tek bir kanun indirilemezse digerlerini engelleme
            continue
        articles = split_articles(text)
        for art_no, body in articles:
            body = clean_legal_text(normalize_ws(body))
            if len(body) < 80:
                continue
            records.append({
                "id": f"mevzuat-{no}-m{art_no}",
                "text": body,
                "label": TOPIC_BY_LAW.get(no, "diger"),
                "source": url,
                "law_no": no,
                "law_name": name,
                "article_no": art_no,
                "license": "Resmi metin (FSEK m.31)",
                "language": "tr",
            })
    return records


def extract_pdf_text(path: Path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


ART_RE = re.compile(r"(?m)^\s*(?:Madde|MADDE)\s+(\d+)\s*(?:[–\-—.]|\s)\s*")


def split_articles(text: str) -> list[tuple[int, str]]:
    matches = list(ART_RE.finditer(text))
    out: list[tuple[int, str]] = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end]
        # sayfa ustbilgisi / altbilgi tekrarlarini at
        body = re.sub(r"(?m)^\s*(?:Resm[iî] Gazete|Sayfa|Kanun No\.?|Kabul Tarihi).*$", "", body)
        out.append((int(m.group(1)), body.strip()))
    return out


def normalize_ws(text: str) -> str:
    text = text.replace("\u00ad", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# PDF dipnot sutunlari metne bitisik rakam dizisi olarak karisir:
#   "... kayda alınması3334353637"   veya   "107 2/7/2018 tarihli ve ..."
_DIGIT_RUN = re.compile(r"(?<=[^\W\d_])[\d\s]{4,}(?=[^\W\d_]|$)", re.UNICODE)
_NUM_SEQ = re.compile(r"(?:\b\d{1,4}\b[ \t]*){4,}")


def clean_legal_text(text: str) -> str:
    """Dipnot/enjeksiyon rakam gurultusunu temizler; madde numaralarini korur."""
    # (1) harfe bitisik uzun rakam dizisi: "alınması3334353637"
    text = _DIGIT_RUN.sub(" ", text)
    # (2) art arda 4+ kisa sayi: "80 81 82 83 ..." (dipnot sutunu)
    text = _NUM_SEQ.sub(" ", text)
    # (3) "107 2/7/2018 tarihli ve 703 sayılı Kanun..." tipi degisiklik notlarini
    text = re.sub(r"\b\d{1,4}\s+\d{1,2}/\d{1,2}/\d{4}\s+tarihli ve\b", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def slugify(value: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    value = value.translate(tr).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "sinif"


# ---------------------------------------------------------------- Hugging Face

def hf_search(query: str, limit: int = 15) -> list[dict]:
    r = _session().get(f"{HF_API}/datasets",
                       params={"search": query, "limit": limit, "full": "true"},
                       timeout=settings.request_timeout)
    r.raise_for_status()
    out = []
    for d in r.json():
        lic = (d.get("cardData") or {}).get("license")
        if isinstance(lic, list):
            lic = ",".join(lic)
        out.append({
            "id": d.get("id"), "downloads": d.get("downloads"), "likes": d.get("likes"),
            "license": lic, "tags": [t for t in (d.get("tags") or []) if t.startswith(("size_categories", "language:", "task_categories"))],
            "last_modified": d.get("lastModified"),
        })
    return out
