"""Gorsel temizlik: SHA-256, perceptual hash, bozuk/dusuk cozunurluk/bulaniklik,
etiket dogrulama, sinif dengesi ve veri sizintisi kontrolu.

Bagimliliklar: Pillow, numpy, imagehash. GPU gerektirmez.
"""
from __future__ import annotations

import hashlib
import io
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

try:
    from PIL import Image, ImageOps
    PIL_OK = True
except Exception:  # pragma: no cover
    PIL_OK = False

import imagehash

QUALITY_DEFAULTS = {
    "min_width": 320,
    "min_height": 240,
    "min_bytes": 8 * 1024,
    "blur_threshold": 60.0,        # Laplacian varyansi; dusuk = bulanik
    "phash_distance": 6,           # <= ise yakin kopya
    "max_aspect": 4.0,
}


@dataclass
class ImageInfo:
    path: str
    sha256: str
    phash: str
    width: int
    height: int
    bytes: int
    blur: float
    status: str = "keep"
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"path": self.path, "sha256": self.sha256, "phash": self.phash,
                "width": self.width, "height": self.height, "bytes": self.bytes,
                "blur": round(self.blur, 2), "status": self.status, "reasons": self.reasons}


def file_sha256(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def laplacian_variance(image: "Image.Image") -> float:
    """Gri tonlamada 4-komsuluk Laplacian varyansi. Odak/bulaniklik olcutu."""
    g = image.convert("L")
    # buyuk gorsellerde hizli calis, kalite karari icin yeter
    if max(g.size) > 1024:
        g.thumbnail((1024, 1024))
    arr = np.asarray(g, dtype=np.float32)
    if arr.size == 0:
        return 0.0
    lap = (
        -4.0 * arr[1:-1, 1:-1]
        + arr[:-2, 1:-1] + arr[2:, 1:-1]
        + arr[1:-1, :-2] + arr[1:-1, 2:]
    )
    return float(lap.var())


def inspect_image(path: Path, q: dict | None = None) -> ImageInfo:
    q = {**QUALITY_DEFAULTS, **(q or {})}
    sha = file_sha256(path)
    size = path.stat().st_size
    reasons: list[str] = []
    status = "keep"
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            ph = str(imagehash.phash(im))
            blur = laplacian_variance(im)
    except Exception as e:
        return ImageInfo(str(path), sha, "", 0, 0, size, 0.0, "reject", [f"bozuk:{type(e).__name__}"])

    if size < q["min_bytes"]:
        reasons.append("cok-kucuk-dosya")
    if w < q["min_width"] or h < q["min_height"]:
        reasons.append(f"dusuk-cozunurluk({w}x{h})")
    if w and h and max(w / h, h / w) > q["max_aspect"]:
        reasons.append("asiri-en-boy")
    if blur < q["blur_threshold"]:
        reasons.append(f"bulanik({blur:.1f})")

    if reasons:
        status = "review" if any(r.startswith("bulanik") or r.startswith("dusuk") for r in reasons) else "reject"
    if any(r.startswith("bozuk") or r == "cok-kucuk-dosya" or r == "asiri-en-boy" for r in reasons):
        status = "reject"
    return ImageInfo(str(path), sha, ph, w, h, size, blur, status, reasons)


def _hamming_hex(a: str, b: str) -> int:
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def dedupe(infos: list[ImageInfo], max_distance: int = 6) -> tuple[list[ImageInfo], list[dict]]:
    """Birebir (SHA-256) ve yakin (pHash) kopyalari isaretler.

    Ilk gorulen dosya 'keep' kalir; sonrakiler 'duplicate' olur.
    Doner: (kayitlar, kopya-raporu)
    """
    seen_sha: dict[str, str] = {}
    # her grup: {"phash": str, "paths": [path, ...]}
    groups: list[dict] = []
    report: list[dict] = []
    # phash'i 8 bitlik kovalara bolerek kaba on eleme
    buckets: dict[int, list[int]] = defaultdict(list)

    for info in infos:
        if info.status == "reject":
            continue
        if info.sha256 in seen_sha:
            info.status = "duplicate"
            info.reasons.append(f"ayni-sha:{Path(seen_sha[info.sha256]).name}")
            report.append({"path": info.path, "duplicate_of": seen_sha[info.sha256], "type": "exact"})
            continue
        seen_sha[info.sha256] = info.path

        if not info.phash:
            continue
        key = int(info.phash[:4], 16) >> 8  # ~8 bit kova
        found = None
        for off in (-1, 0, 1):
            for gi in buckets.get(key + off, []):
                if _hamming_hex(info.phash, groups[gi]["phash"]) <= max_distance:
                    found = gi
                    break
            if found is not None:
                break
        if found is not None:
            rep_path = groups[found]["paths"][0]
            info.status = "duplicate"
            info.reasons.append(f"yakin-phash:{Path(rep_path).name}")
            report.append({"path": info.path, "duplicate_of": rep_path, "type": "near",
                           "distance": _hamming_hex(info.phash, groups[found]["phash"])})
            groups[found]["paths"].append(info.path)
        else:
            buckets.setdefault(key, []).append(len(groups))
            groups.append({"phash": info.phash, "paths": [info.path]})
    return infos, report


def assign_splits(infos: list[ImageInfo], ratios: tuple[float, float, float] = (0.7, 0.2, 0.1),
                  seed: int = 42) -> dict[str, str]:
    """Yakin kopyalari ayni kumeye koyarak sizintisiz train/val/test atamasi yapar."""
    rng = np.random.default_rng(seed)
    # phash gruplarina gore kumele
    by_group: dict[str, list[str]] = defaultdict(list)
    for info in infos:
        if info.status != "keep":
            continue
        by_group[info.phash].append(info.path)
    groups = list(by_group.items())
    rng.shuffle(groups)
    total = sum(len(v) for _, v in groups)
    targets = {"train": ratios[0] * total, "val": ratios[1] * total, "test": ratios[2] * total}
    counts = {"train": 0, "val": 0, "test": 0}
    out: dict[str, str] = {}
    for _, paths in groups:
        split = max(targets, key=lambda s: targets[s] - counts[s])
        for p in paths:
            out[p] = split
        counts[split] += len(paths)
    return out


def split_leakage(infos: list[ImageInfo], splits: dict[str, str], max_distance: int = 6) -> list[dict]:
    """Farkli kumeler arasinda yakin kopya var mi? (regresyon testi icin)"""
    keep = [i for i in infos if i.status == "keep" and i.phash and i.path in splits]
    leaks = []
    for i in range(len(keep)):
        for j in range(i + 1, len(keep)):
            a, b = keep[i], keep[j]
            if splits[a.path] == splits[b.path]:
                continue
            if _hamming_hex(a.phash, b.phash) <= max_distance:
                leaks.append({"a": a.path, "b": b.path, "splits": [splits[a.path], splits[b.path]]})
    return leaks


# ---------------------------------------------------------------- etiketler

def parse_yolo_label(path: Path, expected_classes: int | None = None) -> dict:
    """YOLO detection etiketini okur, gecersiz kutulari duzeltir/isaretler."""
    problems: list[str] = []
    boxes: list[dict] = []
    if not path.exists():
        return {"exists": False, "boxes": [], "problems": ["etiket-dosyasi-yok"], "empty": True}
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return {"exists": True, "boxes": [], "problems": ["bos-etiket"], "empty": True}
    for line_no, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if len(parts) != 5:
            problems.append(f"satir{line_no}:alan-sayisi")
            continue
        try:
            cls = int(float(parts[0]))
            cx, cy, w, h = (float(x) for x in parts[1:])
        except ValueError:
            problems.append(f"satir{line_no}:sayi-hatasi")
            continue
        if expected_classes is not None and not (0 <= cls < expected_classes):
            problems.append(f"satir{line_no}:sinif-araligi({cls})")
        if any(np.isnan(v) for v in (cx, cy, w, h)):
            problems.append(f"satir{line_no}:nan")
            continue
        # koordinat duzeltme: [0,1] araligina sikistir, sifir alanli kutulari at
        x1, y1 = cx - w / 2, cy - h / 2
        x2, y2 = cx + w / 2, cy + h / 2
        clipped = (x1 < 0 or y1 < 0 or x2 > 1 or y2 > 1)
        x1, y1, x2, y2 = max(0.0, x1), max(0.0, y1), min(1.0, x2), min(1.0, y2)
        nw, nh = x2 - x1, y2 - y1
        if nw <= 1e-4 or nh <= 1e-4:
            problems.append(f"satir{line_no}:sifir-alan")
            continue
        if clipped:
            problems.append(f"satir{line_no}:kirpildi")
        boxes.append({"class_id": cls, "cx": round(x1 + nw / 2, 6), "cy": round(y1 + nh / 2, 6),
                      "w": round(nw, 6), "h": round(nh, 6)})
    return {"exists": True, "boxes": boxes, "problems": problems, "empty": not boxes}


def write_yolo_label(path: Path, boxes: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{b['class_id']} {b['cx']:.6f} {b['cy']:.6f} {b['w']:.6f} {b['h']:.6f}" for b in boxes]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def class_balance(label_counts: Counter, warn_ratio: float | None = None) -> dict:
    """Sinif dengesini ozetler.

    `warn_ratio` verilmezse **goreli** esik kullanilir: esit dagilimin 1/3'unden
    azina sahip siniflar "esik alti" sayilir. Boylece 22 sinifli bir sette her sinif
    yanlislikla isaretlenmez (eski sabit 0.15 esigi tum siniflari isaretliyordu).
    """
    total = sum(label_counts.values())
    if not total:
        return {"total": 0, "classes": {}, "min_share": 0, "max_share": 0, "imbalanced": []}
    shares = {str(k): round(v / total, 4) for k, v in label_counts.most_common()}
    if warn_ratio is None:
        warn_ratio = max(0.01, (1.0 / max(len(shares), 1)) / 3.0)
    small = [k for k, s in shares.items() if s < warn_ratio]
    return {
        "total": total,
        "classes": shares,
        "min_share": min(shares.values()),
        "max_share": max(shares.values()),
        "imbalanced": small,
        "warn_ratio": round(warn_ratio, 4),
        "imbalance_ratio": round(max(shares.values()) / max(min(shares.values()), 1e-9), 2),
    }


def scan_images(root: Path, labels_dir: Path | None = None, q: dict | None = None,
                class_names: list[str] | None = None) -> dict:
    """Bir klasordeki tum gorselleri inceler, kopyalari ve etiket sorunlarini raporlar."""
    q = {**QUALITY_DEFAULTS, **(q or {})}
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in exts and p.is_file())
    infos = [inspect_image(p, q) for p in files]
    infos, dup_report = dedupe(infos, q["phash_distance"])

    label_issues: list[dict] = []
    label_counts: Counter = Counter()
    if labels_dir and labels_dir.exists():
        for info in infos:
            stem = Path(info.path).stem
            candidates = list(labels_dir.rglob(stem + ".txt"))
            result = parse_yolo_label(candidates[0], len(class_names) if class_names else None) \
                if candidates else parse_yolo_label(Path("__yok__"))
            if result["problems"]:
                label_issues.append({"path": info.path, "problems": result["problems"]})
                if info.status == "keep":
                    info.status = "review"
                    info.reasons.extend(result["problems"][:3])
            for b in result["boxes"]:
                label_counts[b["class_id"]] += 1
            if result.get("empty") and info.status == "keep":
                info.reasons.append("eticetsiz")

    status_counts = Counter(i.status for i in infos)

    # Etiket dosyasi yoksa (siniflandirma / sinif klasoru duzeni) sinifi klasor adindan al.
    class_counts: Counter = Counter()
    known_classes = set(class_names or [])
    if label_counts:
        for cls_id, n in label_counts.items():
            name = class_names[cls_id] if class_names and cls_id < len(class_names) else f"class_{cls_id}"
            class_counts[name] += n
    else:
        for info in infos:
            if info.status == "reject":
                continue
            folder = Path(info.path).parent.name
            if known_classes and folder not in known_classes:
                continue
            class_counts[folder] += 1

    return {
        "files": len(files),
        "status": dict(status_counts),
        "images": [i.as_dict() for i in infos],
        "duplicates": dup_report,
        "label_issues": label_issues[:200],
        "label_counts": dict(label_counts),
        "class_counts": dict(class_counts),
        "class_balance": class_balance(class_counts),
        "quality_config": q,
    }
