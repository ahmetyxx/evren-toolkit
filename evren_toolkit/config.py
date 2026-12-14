"""Merkezi yapilandirma: yollar, disk kontrolu, ortam degiskenleri.

C: surucusunu doldurmamak icin buyuk veriler varsayilan olarak D: uzerinde tutulur.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# D: uzerinde yazilabilir bir kok varsa onu kullan, yoksa proje icine dus.
_PREFERRED_DATA_ROOT = Path("D:/EVREN-Data")
_FALLBACK_DATA_ROOT = PROJECT_ROOT / "data"


def _pick_data_root() -> Path:
    for candidate in (_PREFERRED_DATA_ROOT, _FALLBACK_DATA_ROOT):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue
    raise RuntimeError("Yazilabilir veri koku bulunamadi (D: ve proje dizini denendi)")


@dataclass
class Settings:
    data_root: Path = field(default_factory=_pick_data_root)
    min_free_gb: float = 5.0          # islem basina guvenli bos alan esigi
    max_file_mb: int = 500            # EVREN: dosya basina 500 MB
    max_zip_gb: int = 30              # EVREN: ZIP basina 30 GB
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "minimaxai/minimax-m3.1-flash"
    nvidia_model_alt: str = "mistralai/mistral-large-4-1t-a52b"
    user_agent: str = "EVREN-Dataset-Toolkit/0.1 (kisisel arastirma; iletisim: yerel kullanici)"
    request_timeout: int = 60
    download_retries: int = 4

    # ---- turetilmis yollar ----
    @property
    def downloads(self) -> Path:
        return self.data_root / "downloads"

    @property
    def work(self) -> Path:
        return self.data_root / "work"

    @property
    def exports(self) -> Path:
        return self.data_root / "exports"

    @property
    def cache(self) -> Path:
        return self.data_root / "cache"

    @property
    def state_db(self) -> Path:
        return self.data_root / "state.sqlite"

    @property
    def reports(self) -> Path:
        return PROJECT_ROOT / "reports"

    @property
    def nvidia_api_key(self) -> str | None:
        return os.environ.get("NVIDIA_API_KEY") or os.environ.get("NVIDIA_NIM_API_KEY")

    @property
    def evren_api_key(self) -> str | None:
        return os.environ.get("EVREN_API_KEY")

    def ensure_dirs(self) -> None:
        for p in (self.downloads, self.work, self.exports, self.cache, self.reports):
            p.mkdir(parents=True, exist_ok=True)

    def dataset_dir(self, dataset_id: str) -> Path:
        return self.work / dataset_id

    def disk_free_gb(self, path: Path | str | None = None) -> float:
        target = str(path or self.data_root)
        usage = shutil.disk_usage(target)
        return round(usage.free / 1e9, 2)

    def require_free_space(self, needed_bytes: int, path: Path | str | None = None) -> None:
        free = self.disk_free_gb(path) * 1e9
        margin = self.min_free_gb * 1e9
        if free - needed_bytes < margin:
            raise InsufficientSpace(
                f"Yetersiz disk alani: gereken ~{needed_bytes / 1e9:.2f} GB, "
                f"bos {free / 1e9:.2f} GB, korunacak esik {self.min_free_gb} GB"
            )


class InsufficientSpace(RuntimeError):
    pass


settings = Settings()
settings.ensure_dirs()

# EVREN'in dogrulanmis sinirlari (2026-12, evren.ssyz.org.tr kullanim kilavuzu)
EVREN_LIMITS = {
    "max_file_mb": 500,
    "max_zip_gb": 30,
    "image_ext": [".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".gif", ".mp4", ".avi", ".mov", ".webm", ".mkv"],
    "text_ext": [".jsonl", ".json", ".csv", ".tsv", ".parquet", ".xlsx", ".txt", ".md", ".pdf", ".docx", ".sqlite"],
    "import_formats": [
        "YOLO Detection", "YOLO Segmentation", "YOLO OBB", "COCO JSON", "Pascal VOC XML",
        "sinif klasorleri (siniflandirma)", "DICOM seri", "etiketsiz duz dosyalar",
    ],
    "record_import_formats": ["JSONL", "CSV", "TSV", "Parquet", "Excel (XLSX)", "SQLite", "JSON", "TXT"],
}
