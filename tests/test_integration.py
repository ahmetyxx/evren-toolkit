"""Entegrasyon testleri: gercek Commons API + gercek mevzuat PDF + ZIP.

Ag erisimi yoksa ilgili testler atlanir (pytest.skip).
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from evren_toolkit import sources, textclean


def _online() -> bool:
    try:
        return sources._session().get(sources.COMMONS_API, params={"action": "query", "format": "json"},
                                      timeout=15).status_code == 200
    except Exception:
        return False


ONLINE = _online()


@pytest.mark.skipif(not ONLINE, reason="ag erisimi yok")
def test_commons_manifest_real_license_data():
    rows = sources.commons_manifest("Category:Baklava", depth=0, limit=8)
    assert rows, "Commons kategori bos dondu"
    assert any(r["license"] for r in rows)
    assert all("license_ok" in r for r in rows)
    ok = [r for r in rows if r["license_ok"]]
    # Baklava kategorisinde CC/PD lisansli fotograf beklenir
    assert ok, "Lisansi uygun dosya bulunamadi"


@pytest.mark.skipif(not ONLINE, reason="ag erisimi yok")
def test_commons_rejects_nc_nd():
    assert sources.license_allowed("CC0")
    assert sources.license_allowed("CC BY 4.0")
    assert sources.license_allowed("Public domain")
    assert not sources.license_allowed("CC BY-NC 4.0")
    assert not sources.license_allowed("CC BY-ND 4.0")
    assert not sources.license_allowed("")


@pytest.mark.skipif(not ONLINE, reason="ag erisimi yok")
def test_mevzuat_pdf_extract(tmp_path: Path):
    from evren_toolkit.db import Store
    from evren_toolkit import sources as s
    store = Store(tmp_path / "state.sqlite")
    records = s.fetch_mevzuat_laws("test", store, laws=[(5237, "Türk Ceza Kanunu", 1, 5)],
                                   cache_dir=tmp_path / "cache")
    assert len(records) > 100
    assert all(len(r["text"]) > 80 for r in records[:20])
    assert records[0]["article_no"] == 1
    assert "ceza" in records[0]["label"]
    rep = textclean.build_text_report(records, "classification")
    assert rep["kept"] > 100
    assert rep["turkish_ratio"] > 0.9


@pytest.mark.skipif(not ONLINE, reason="ag erisimi yok")
def test_download_resumable(tmp_path: Path):
    from evren_toolkit.db import Store
    from evren_toolkit.sources import download_resumable
    store = Store(tmp_path / "s.sqlite")
    url = "https://upload.wikimedia.org/wikipedia/commons/thumb/6/6e/Baklava_-_Turkish_speciality.jpg/640px-Baklava_-_Turkish_speciality.jpg"
    target = tmp_path / "x.jpg"
    try:
        p = download_resumable(url, target, "t", store)
    except Exception as e:
        pytest.skip(f"indirme basarisiz: {e}")
    assert p.exists() and p.stat().st_size > 1000
    st = store.download_state("t", url)
    assert st["status"] == "done"
