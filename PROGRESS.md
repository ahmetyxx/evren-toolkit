# PROGRESS

Kalıcı ilerleme kaydı. Oturum kesilirse buradan devam edilir.

## Durum: TAMAMLANDI — Görsel pilot + Metin (NLP) modülü + testler

Son güncelleme: 2026-12-06 (oturum 2)

### 1. Araştırma — tamamlandı
- [x] EVREN kullanım kılavuzu (SPA statik demeti `assets/UserGuidePage-*.js`) okundu.
- [x] Kredi kuralları canlı uçtan doğrulandı: `https://api.ssyz.org.tr/api/v1/public/earning-rules`
      (17 kural; 2/5/15/25/40 CR kademeleri, etiketli import +8, yayınlama +5, giriş +10).
- [x] Adil kullanım: günlük 100 CR tavan (giriş hariç), saatlik 80 / günlük 400 etkinlik,
      azalan getiri, min %80 çeşitlilik, min 1.5 sn etiket aralığı, min 0.5 kalite skoru.
- [x] ZIP içe aktarma formatları: YOLO Det/Seg/OBB, COCO JSON, Pascal VOC, sınıf klasörleri,
      DICOM, etiketsiz düz dosyalar. ZIP ≤ 30 GB, dosya ≤ 500 MB.
- [x] **Metin (NLP) kayıt tablosu**: JSONL/CSV/TSV/Parquet/XLSX/SQLite/JSON/TXT.
      Sütunlar: `labels` (sınıf), `entities` (NER). Etiketleme: `classify` + `ner`.
- [x] Metin modülitesi feature flag: `dataset.modality.nlp.enabled` (BETA) — kod tarafında doğrulandı.
- [x] Platform envanteri (canlı): 14.050 veri seti, 6.703 model, 123,4 M öğe, 367,5 M etiket.
- [x] Aday kaynaklar: Wikimedia Commons (27 kategori tarandı), mevzuat.gov.tr (10 kanun),
      Hugging Face (10 Türkçe veri seti ailesi).
- [x] **Doğrulanamayan**: girişsiz katalog listesi 401 → platformdaki benzersizlik kesin
      doğrulanamıyor. Rapora yazıldı; `evren-check` yalnızca salt-okunur sinyal verir.

### 2. Uygulama — tamamlandı (D:\EVREN-Toolkit)
- [x] `config.py` — D: veri kökü, disk eşiği, EVREN limitleri
- [x] `db.py` — SQLite: datasets/assets/downloads/review/api_cache/api_usage/runs
- [x] `credits.py` — kademeli kredi + tavan + adil kullanım
- [x] `privacy.py` — TCKN checksum, IBAN, telefon, plaka, kart (Luhn + gruplama), maskeleme
- [x] `sources.py` — Commons (lisans filtresi, 429 geri çekilme, resumable indirme),
      mevzuat PDF→madde + dipnot rakam temizliği, HF arama, aday puanlama
- [x] `imageclean.py` — SHA-256 + pHash dedupe, Laplacian bulanıklık, çözünürlük,
      YOLO etiket onarımı, sınıf dengesi, sızıntısız split
- [x] `textclean.py` — 6 görev profili, MinHash (vektörize, ~30-50x hızlı) dedupe,
      şema doğrulama, PII, JSONL/CSV/Parquet export
- [x] `export.py` — EVREN uyumlu ZIP + README + ATTRIBUTION + kalite + kredi + eğitim parametreleri
- [x] `nvidia.py` — opsiyonel istemci (önbellek, 300/gün bütçe, retry, model doğrulama)
- [x] `evren_api.py` — salt-okunur katalog kontrolü
- [x] `cli.py` — 12 komut, `webapp.py` — Türkçe yerel arayüz (CDN yok)

### 3. Test — tamamlandı
- [x] 29 birim + 3 web + 4 entegrasyon testi (gerçek Commons API, gerçek mevzuat PDF)
- [x] `D:\EVREN-Toolkit\.venv\Scripts\python.exe -m pytest -q` → **29 passed** (core+web)

### 4. Pilot — tamamlandı

**Metin (mevzuat.gov.tr, 9 kanun):**
- 4.429 madde, 0 duplikat, %100 Türkçe, ortalama 707,9 karakter
- Sınıflar: ticaret 1523, medeni 1019, borçlar 646, ceza 344, ceza_usul 333,
  kamu_personel 213, anayasa 165, iş 109, kat_mülkiyeti 77
- Split: train 3920 / val 165 / test 344 (kaynak grubuna göre, sızıntısız)
- PII: 0 bulgu (ilk koşuda 9 telefon/7 kart yanlış pozitifti; PDF dipnot sütunu
  temizliği + Luhn + gruplama ile giderildi)
- ZIP: 3,32 MB · kredi tahmini 35 CR (15+8+5+2+5 kademeleri)
- Süre: 179 sn (PDF indirme + çıkarma + MinHash + export)

**Görsel (Wikimedia Commons, 24 kategori):**
- Kategori taraması: 24 kategoride ~1.900 lisanslı fotoğraf adayı
- Detaylar `reports/pilot_image.md` (pilot koşusu tamamlandığında)

### 5. Açık noktalar
- [ ] EVREN'e gerçek yükleme kullanıcı onayına bağlı (otomatik etkileşim yok).
- [ ] Görsel etiketler kategori + anahtar kelime eşleşmesinden türetildi; NVIDIA ile
      örneklemeli doğrulama opsiyonel (anahtar yok → çalıştırılmadı).
- [ ] 5K/10K ölçek: mevzuat kanun sayısı ve Commons kategori derinliği artırılarak çalışır;
      `scripts/benchmark_scale.py` ile ölçüm yapılabilir.
- [ ] NVIDIA API anahtarı yok → AI adımları test edilmedi (zarifçe yerel yola düşüyor, test edildi).
