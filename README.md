# EVREN Dataset Toolkit

EVREN (evren.ssyz.org.tr) platformuna **kaliteli, benzersiz ve lisansı uygun** veri setleri
kazandırmak için yarı otomatik hazırlama aracı. Görsel (nesne/sınıflandırma) ve metin (NLP)
veri setlerini uçtan uca hazırlar: keşif → indirme → temizlik → kalite kontrolü → EVREN uyumlu ZIP
→ kredi tahmini.

> Yükleme ve yayınlama **kullanıcı kontrolündedir**. Araç platformla otomatik etkileşim kurmaz,
> bot tespitini aşmaya çalışmaz, kredi için yapay veri şişirmez.

## Hızlı başlangıç (Windows)

```bat
kurulum.bat
evren.bat doctor
```

`doctor` disk, veri kökü, EVREN limitleri, NVIDIA anahtarı ve model kimliklerini raporlar.

### Görsel pilot (Wikimedia Commons → ~1000 görsel)

```bat
:: tek komutla uçtan uca (indirme + temizlik + ZIP + kredi raporu)
.venv\Scripts\python.exe scripts\pilot_image.py 1000

:: ya da adım adım (CLI)
evren.bat build-image --pilot 1000
evren.bat clean-image --dataset img-commons-<zaman>
evren.bat export-image --dataset img-commons-<zaman>
```

### Metin pilotu (mevzuat.gov.tr → madde korpusu)

```bat
:: tek komutla uçtan uca
.venv\Scripts\python.exe scripts\pilot_text.py

:: ya da adım adım (CLI)
evren.bat mevzuat --limit 6000
evren.bat export-text --dataset text-mevzuat-tr
```

### Web arayüzü

```bat
web.bat        :: http://127.0.0.1:8765
```

### Testler

```bat
test.bat       :: veya  .venv\Scripts\python.exe run_tests.py
```

## Komutlar

| Komut | Açıklama |
|---|---|
| `doctor` | Ortam/disk/API/model durumu |
| `candidates` | Veri seti adayları ve 100 üzerinden puanlama |
| `commons-plan` | Commons kategorisinden lisanslı görsel listesi (indirme yok) |
| `build-image` | Lisanslı görselleri indirir, JPEG'e normalize eder |
| `clean-image` | SHA-256/pHash kopya, bulanıklık, çözünürlük, etiket onarımı, split |
| `export-image` | EVREN uyumlu ZIP (README, ATTRIBUTION, kalite, kredi, eğitim parametreleri) |
| `mevzuat` | Resmî mevzuat PDF'lerini madde düzeyinde ayrıştırır |
| `text-report` | Herhangi bir JSONL/CSV/Parquet metin dosyası için kalite raporu |
| `export-text` | JSONL/CSV/Parquet + dataset card ZIP'i |
| `estimate` | Kredi tahmini |
| `hf-search` | Hugging Face aday araması (lisans etiketiyle) |
| `evren-check` | EVREN kataloğunda **salt-okunur** başlık benzerliği kontrolü |

## Text (NLP) hattı

EVREN metin veri setleri kayıt tablosu ile çalışır. Araç 6 görev profili üretir:

| Profil | Zorunlu alanlar | Kullanım |
|---|---|---|
| `classification` | `text`, `label`/`labels` | Konu/duygu/niyet sınıflandırma |
| `ner` | `text`, `entities[{start,end,label}]` | Varlık tanıma |
| `instruction` | `messages[{role,content}]` | SFT / sohbet |
| `rag` | `question`, `answer`, `context[]` | Retrieval-augmented QA |
| `tool_calling` | `messages`, `tools[]` | Fonksiyon çağrısı |
| `pretrain` | `text` | Ham dil modelleme |

```bat
:: herhangi bir metin dosyasını denetle
evren.bat text-report --path veri.jsonl --task classification

:: mevzuat korpusu
evren.bat mevzuat
evren.bat export-text --dataset text-mevzuat-tr

:: NVIDIA ile örneklemeli denetim (anahtar varsa)
.venv\Scripts\python.exe scripts\enrich_text.py --sample 25
```

Kalite kontrolleri: SHA-256 + MinHash yakın kopya, şema doğrulama, Türkçe oranı,
uzunluk aralığı, sınıf dengesi, PII (TCKN checksum + Luhn kart + PDF dipnot gürültüsü filtresi),
kaynak grubuna göre sızıntısız split.

## Önerilen katkı türü

Araştırma sonucu: **birincil kaynaklı, yapılandırılmış Türkçe metin korpusu** en verimli ve
en doğrulanabilir katkıdır (resmî mevzuat → madde düzeyinde, kanun + madde + konu etiketi).
Görsel hat kültürel miras için ikincil olarak korunur.
Ayrıntılı karşılaştırma: `REPORT.md` §4.


## Doğrulanmış EVREN kuralları (2026-12)

Kaynak: <https://evren.ssyz.org.tr/pricing>, canlı uç
`https://api.ssyz.org.tr/api/v1/public/earning-rules`, kullanım kılavuzu bundle'ı.

| Kural | Değer |
|---|---|
| Veri ekleme kademeleri | 100→2 CR, 500→5 CR, 1000→15 CR, 5000→25 CR, 10000→40 CR |
| Etiketli ZIP bonusu | +8 CR (günde 5 işlem) |
| Veri seti yayınlama | +5 CR (günde 3 işlem) |
| Günlük giriş | +10 CR |
| Günlük katkı tavanı | 100 CR (giriş hariç) |
| Etkinlik limitleri | saatlik 80, günlük 400 |
| Çeşitlilik | min %80; yayınlanmamış setler kilometre taşı saymaz |
| Dosya / ZIP | ≤ 500 MB / ≤ 30 GB |
| Görsel içe aktarma | YOLO Det/Seg/OBB, COCO JSON, Pascal VOC, sınıf klasörleri, DICOM |
| Metin (NLP, BETA) | Kayıt tablosu: JSONL, CSV, TSV, Parquet, XLSX, SQLite, JSON, TXT |

> Dikkat: kilometre taşları aynı veri setine **eklenen** öğe sayısına göre ilerler ve
> kademeler birikimlidir. Araç tahminleri bu varsayımla üretir; gerçek kazanım platformun
> benzersizlik/kalite kapısına bağlıdır.

## Mimari

```
evren_toolkit/
  config.py      yollar, disk eşiği, EVREN limitleri, ortam
  db.py          SQLite: veri setleri, öğeler, indirmeler, inceleme kuyruğu, API önbelleği
  credits.py     kademeli kredi + tavan + adil kullanım politikası
  privacy.py     TCKN (checksum), IBAN, telefon, e-posta, plaka, kart tespiti/maskeleme
  sources.py     Commons API + resumable indirme, mevzuat PDF→madde, HF arama, aday puanlama
  imageclean.py  SHA-256 + pHash dedupe, Laplacian bulanıklık, YOLO etiket onarımı, split
  textclean.py   6 görev profili, MinHash dedupe, şema doğrulama, JSONL/CSV/Parquet export
  nvidia.py      opsiyonel NVIDIA istemcisi (önbellek, bütçe, retry, model doğrulama)
  export.py      EVREN uyumlu ZIP + belgeler + kredi raporu + eğitim parametreleri
  cli.py         komut satırı
  webapp.py      Türkçe yerel web arayüzü (harici CDN yok)
```

## Depolama

- Veri kökü: `D:\EVREN-Data` (yoksa proje içi `data/`). C: sürücüsü yalnızca kod içindir.
- İndirme öncesi boş alan kontrolü; eşik altında işlem reddedilir.
- Kesintiden devam: `.part` dosyaları ve `downloads` tablosu.

### Ölçülen performans (Windows, i5-13420H, 16 GB)

| İşlem | Süre | Not |
|---|---|---|
| Görsel indirme (1280px önizleme) | **0,49 sn/görsel** | 3 eşzamanlı, 0,35 sn aralık |
| Görsel temizlik (SHA-256 + pHash) | ~0,05 sn/görsel | CPU, akış tabanlı |
| Mevzuat indirme + PDF→madde | **179 sn** | 9 kanun / 4.429 madde |
| Metin MinHash dedupe (4.4K kayıt) | ~10 sn | vektörize imza |
| Tepe RAM (görsel hattı) | < 500 MB | GPU gerekmez |

## NVIDIA API (opsiyonel)

- Anahtar: `NVIDIA_API_KEY` ortam değişkeni. Yoksa tüm AI adımları yerel yöntemlere düşer.
- Modeller canlı `/v1/models` ucuyla doğrulanır: `minimaxai/minimax-m3.1-flash`,
  `mistralai/mistral-large-4-1t-a52b`, `nvidia/nemotron-3.5-embed-8b`,
  `nvidia/nemotron-3.5-content-safety`, `fastino/gliner2-pii`.
- Her istek içerik hash'i ile önbelleklenir; günlük çağrı bütçesi 300; 429'da üstel geri çekilme.
- **Her görsel/metin LLM'e gönderilmez** — yalnızca düşük güvenli örneklem.

## Lisans politikası

Yalnızca yeniden dağıtıma ve model eğitimine izin veren lisanslar kabul edilir:
CC0, Public Domain, CC BY, CC BY-SA. **NC ve ND lisanslar reddedilir.**
Her öğe için yazar/lisans/kaynak URL `ATTRIBUTION.md`'ye yazılır.
