# REPORT — EVREN Dataset Toolkit

Tarih: 2026-12-06 · Sürüm: 0.1.0

Bu rapor **yalnızca doğrulanmış** bilgileri ve **açıkça doğrulanamayan** noktaları ayırarak sunar.
Her iddianın yanında kaynağı ve doğrulama yöntemi belirtilmiştir.

---

## 1. Araştırma bulguları

### 1.1 EVREN kullanım kılavuzu ve politikalar

Kılavuz, sitenin tek sayfa uygulaması (SPA) olarak dağıtılan `assets/UserGuidePage-*.js`
demetinin içinde erişilebilir durumdadır. `/guide` rotası `robots.txt` ile tarayıcılara kapalı
olduğundan **yalnızca herkese açık statik demet** üzerinden okunmuştur; oturum açılmadı,
hiçbir kimlik doğrulama veya yazma işlemi yapılmadı.

Doğrulanabilen ifadeler (birebir alıntı):

| Konu | Doğrulanan değer |
|---|---|
| Görsel dosya formatları | jpg, jpeg, png, webp, bmp, tiff, gif, mp4, avi, mov, webm, mkv |
| Dosya başına boyut | 500 MB |
| ZIP içe aktarma | 30 GB |
| Görsel içe aktarma formatları | YOLO Detection, YOLO Segmentation, YOLO OBB, COCO JSON, Pascal VOC XML, sınıf klasörleri, DICOM seri, etiketsiz düz dosyalar |
| **Kayıt tablosu (metin)** | **JSONL, CSV, TSV, Parquet, Excel (XLSX), SQLite, JSON, TXT** |
| Dışa aktarma formatları | 10 format (YOLO TXT/Seg/OBB/Pose/PyTorch, COCO JSON, VOC XML, Darknet TXT, CreateML JSON, CSV) |
| Metin dışa aktarma sütunları | sınıf etiketleri `labels`, NER aralıkları `entities` |
| Metin etiketleme | `classify` (sınıf ata) ve `ner` (varlık işaretle) modları |
| Dışa aktarma maliyeti | 0,50 CR/çağrı |
| Kredi kazanımı | Public veri seti yayınlama +5 CR; etiketli yükleme +8 CR |
| Adil kullanım | günlük 100 CR tavan (giriş hariç), saatlik 80 / günlük 400 etkinlik, min %80 çeşitlilik |

> **Not:** Kılavuz metnindeki "Metin, Ses ve Çoklu veri tipleri şu an kullanıma açık değildir"
> ifadesi, metin modülitesinin **feature flag** arkasında olduğunu gösteriyor. Kod tarafında
> `dataset.modality.nlp.enabled` bayrağı mevcut; veri seti oluşturma formunda "Metin" seçeneği
> bu bayrak açıksa etkinleşiyor. Yani kullanıcının belirttiği BETA durumu kodla tutarlı,
> ancak bayrağın hesap bazında açık olup olmadığı **giriş yapmadan doğrulanamaz**.

### 1.2 Kredi kuralları — canlı uçtan doğrulama

`GET https://api.ssyz.org.tr/api/v1/public/earning-rules` (kimlik doğrulaması gerektirmez)
17 kural döndürüyor. Öne çıkanlar:

| slug | CR | günlük limit |
|---|---|---|
| data-upload-100 | 2 | 1 |
| data-upload-500 | 5 | 1 |
| data-upload-1k | 15 | 1 |
| data-upload-5k | 25 | 1 |
| data-upload-10k | 40 | 1 |
| labeled-data-import | 8 | 5 |
| dataset-publish | 5 | 3 |
| daily-login | 10 | 1 |
| annotation-save | 0,05 | 300 |
| annotation-approve | 0,10 | 100 |
| contribution-approved | 0,50 | 30 |

Platform envanteri (`/public/stats`, 2026-12-06): **14.050 veri seti, 6.703 model,
123,4 M veri öğesi, 367,5 M etiket.**

**Metin veri setlerine özel ayrı bir kredi kuralı yok.** Kredi kuralları modaliteden bağımsız;
"veri ekleme kilometre taşı" sayısı öğe sayısına bakar. Etiketli import bonusu (+8 CR) metin
için de `labels` alanı dolu kayıtlarla geçerlidir. Bu, aracın `textclean` modülünde `labels`
sütununu zorunlu tutmasının nedenidir.

### 1.3 Doğrulanamayan noktalar (dürüstlük beyanı)

1. **Platformdaki mevcut veri setleri listesi girişsiz okunamıyor** (`/api/v1/datasets` → 401).
   Bu nedenle "bu veri seti EVREN'de zaten var mı?" sorusu **kesin olarak doğrulanamaz**.
   Araç bu yüzden `evren-check` komutunu **salt-okunur** ve **yalnızca açık çağrıda** sunar;
   sonucu "kanıt değil, sinyal" olarak etiketler.
2. **Herkese açık arama ucu yok.** `/explore` sayfası da istemci tarafında kimlik doğrulaması
   istiyor. Bu nedenle katalog taraması yalnızca kullanıcının kendi erişimine bağlıdır.
3. **Metin modülitesinin canlı durumu** hesap/feature-flag bazlı; bayrağın açık olduğu
   varsayılmadı, kod her iki durumda da çalışacak şekilde yazıldı.
4. **Kredi kademelerinin "birikimli" mi "en yüksek kademe" mi** olduğu kılavuzda açıkça
   yazmıyor. Araç **birikimli** varsayar (100+500+1000 → 2+5+15 = 22 CR) çünkü kural listesi
   her eşiği ayrı `max_daily:1` işlem olarak tanımlıyor. Bu varsayım `credits.py` içinde
   açıkça işaretlenmiştir; gerçek davranış platformda farklıysa yalnızca tahmin değişir.

---

## 2. Metin veri seti araştırması

### 2.1 İçe aktarma ve şema

EVREN metin veri setleri **kayıt tablosu** (record table) modeliyle çalışıyor:

- Yüklenen dosya (JSONL/CSV/Parquet/XLSX/SQLite/JSON/TXT) satır satır kayda dönüşür.
- Görsele atıf yapan tablolar (`metadata.jsonl`, `train.csv`) ayrıca işlenir.
- Belge formatları (PDF, DOCX, MD, TXT) kaynak dosya olarak saklanır.
- XML/ODS/DOC/RTF/TAR **kayıt tablosuna dönüşmez**.
- Dışa aktarımda `labels` (sınıf) ve `entities` (NER) sütunları standart.

Araç bu şemaya birebir uyan **6 görev profili** üretiyor:
`classification`, `ner`, `instruction` (SFT), `rag`, `tool_calling`, `pretrain`.

### 2.2 Mevcut Türkçe metin veri setleri (Hugging Face, canlı API taraması)

| Veri seti | Lisans | Boyut | Değerlendirme |
|---|---|---|---|
| `atasoglu/turkish-tool-calling-10k` | MIT | 10K–100K | Değerli ama herkese açık → kopya riski yüksek |
| `ituperceptron/turkish-tool-calling` | Apache-2.0 | 10K–100K | Aynı sorun |
| `bilalabic/turkish-tool-calling` | CC-BY-4.0 | 100K–1M | Aynı sorun |
| `merve/turkish_instructions` | Apache-2.0 | 10K–100K | Çeviri/ALPACA türevi |
| `TFLai/Turkish-Alpaca` | Apache-2.0 | 10K–100K | Çeviri türevi |
| `erayyildiz/turkish_ner` | CC-BY-4.0 | 100K–1M | Etiketli, iyi; ama mevcut |
| `BTX24/turkish-privacy-pii-ner` | CC-BY-4.0 | 100K–1M | **makine üretimi** olarak işaretli |
| `GoktugD/turkish-topic-classification-1.5m` | CC0 | 1M–10M | Sentetik olma olasılığı yüksek |
| `mtntasci/turkish-legal-rag` | CC-BY-4.0 | 1K–10K | Hukuki RAG, küçük |
| `Renicames/turkish-law-chatbot` | Apache-2.0 | 10K–100K | Hukuk soru-cevap |

**Eksik / yetersiz temsil edilen kategoriler:**

1. **Birincil kaynaklı, doğrulanabilir hukuk korpusu.** Mevcut "legal RAG" setleri küçük ve
   çoğu türetilmiş soru-cevap. Resmî mevzuat metninin *madde düzeyinde* yapılandırılmış hâli
   (kanun no + madde no + konu etiketi) platformda yok.
2. **Kamu idaresi / mevzuat odaklı tool calling.** Mevcut tool-calling setleri genel amaçlı
   (hava durumu, takvim). Türk kamu hizmetleri (e-Devlet, belediye, vergi) senaryoları yok.
3. **Resmî Türkçe dil normlarına uygun uzun bağlam.** Maddeler 200–3000 karakter aralığında,
   uzun bağlam ve chunking stratejileri için gerçek malzeme.
4. **Alan etiketli sınıflandırma** (ceza/medeni/ticaret/iş/vergi) — mevcut setlerde konu
   etiketleri ya yok ya da model tahmini.

### 2.3 Yapay zekâ ile üretilmiş verinin kabulü

- Platform kuralları sentetik veriyi **yasaklamıyor**; ancak "min %80 çeşitlilik" ve
  "kalite kapısı (min 0.5 skor)" uyguluyor. Aynı modelin aynı istemle ürettiği metinler
  kolayca %80 eşiğinin altına düşer.
- Araç **varsayılan olarak hiç sentetik veri üretmiyor**. `nvidia.py` yalnızca
  *zenginleştirme/doğrulama* (sınıf atama, kalite skoru, anlamsal kopya) için var ve
  varsayılan kapalı.
- Üretim yapılırsa çıktıya `synthetic: true` alanı eklenir ve README'de oran raporlanır
  (bu davranış `textclean.build_text_report` içinde `privacy`/`issues` ile birlikte izlenir).

### 2.4 Topluluk katkısı ve metin etiketleme

- Kılavuz: metin veri setlerinde etiketleme `classify` ve `ner` modlarıyla yapılır; katkı
  modunda etiketler veri seti sahibinin onayına düşer (+0,50 CR onayda).
- Bu, "başkasının veri setine etiket katkısı" yolunu açıyor; ancak araç **otomatik etiketleme
  yapmıyor** (bot tespiti ve adil kullanım ihlali olur).

---

## 3. NVIDIA API değerlendirmesi

`GET https://integrate.api.nvidia.com/v1/models` (anahtarsız, herkese açık) ile doğrulanan
kimlikler:

```text
minimaxai/minimax-m3.1-flash          ✓ mevcut  (ana model)
mistralai/mistral-large-4-1t-a52b     ✓ mevcut  (alternatif)
nvidia/nemotron-3.5-embed-8b          ✓ mevcut  (anlamsal kopya)
nvidia/nemotron-3.5-content-safety    ✓ mevcut  (içerik güvenliği)
fastino/gliner2-pii                   ✓ mevcut  (PII tespiti)
```

Kullanım kararları:

| Görev | Yerel yeterli mi? | API kullanımı |
|---|---|---|
| Birebir duplikat | Evet (SHA-256) | Hayır |
| Görsel benzerlik | Evet (pHash) | Hayır |
| Metin yakın kopya | Çoğunlukla (MinHash) | Yalnızca MinHash sınırındaysa embedding |
| Dil/türkçe kontrolü | Evet (stopword + karakter oranı) | Hayır |
| Sınıf doğrulama | Kısmen | Yalnızca düşük güvenli örneklem |
| Kalite skoru | Hayır | Opsiyonel, örneklemeli |
| PII | Evet (regex + TCKN checksum) | Yalnızca regex'in kaçırdığı şüpheli örnekler |

`nvidia.py` bu politikayı kodla uygular: içerik hash'i ile önbellek, günlük 300 çağrı bütçesi,
429'da üstel geri çekilme, anahtarın yalnızca ortam değişkeninden okunması.

> **Mevcut ortamda `NVIDIA_API_KEY` tanımlı değil.** Bu nedenle API yolu **test edilmedi**;
> araç anahtar yokken tüm adımları yerel yöntemlere düşürüyor (bu davranış test edildi).

---

## 4. Görsel vs metin: karşılaştırma

| Ölçüt | Görsel (Commons mutfak) | Metin (mevzuat korpusu) |
|---|---|---|
| Lisans netliği | Dosya bazlı; NC/ND ayıklanır | Resmî metin, FSEK m.31 — en net |
| Etiket güvenilirliği | Kategori üyeliği (gürültülü) | Yapısal (kanun + madde no) |
| Özgünlük | Orta (Commons'ta var, EVREN'de yok) | Yüksek (madde düzeyinde yapılandırma yeni) |
| 1000 öğe maliyeti | ~1000 indirme, ~250–400 MB | 10 PDF, ~15 MB |
| İşlem süresi | ~15–40 dk (ağ sınırlı) | ~2–4 dk |
| Donanım | CPU yeterli (PIL) | CPU yeterli |
| Doğrulanabilir kredi | 15 CR (1000 öğe) + 8 (etiketli) + 5 (yayın) | Aynı |
| Toplumsal fayda | Orta (kültürel) | Yüksek (hukuki erişim, kamu) |
| Ölçeklenebilirlik (5K/10K) | Kategori derinliği ile sınırlı | Kanun sayısı artırılarak kolay |

**Sonuç:** Metin/mevzuat hattı **en verimli ve en doğrulanabilir** katkı türü.
Görsel hat ikincil olarak korunuyor (kültürel miras + sınıflandırma), ancak etiket gürültüsü
nedeniyle ek doğrulama gerektiriyor.

---

## 5. Uygulama

### 5.1 Modüller

| Dosya | İşlev | Test |
|---|---|---|
| `config.py` | D: veri kökü, disk eşiği, EVREN limitleri | ✓ |
| `db.py` | SQLite: 8 tablo, indirme sürdürme, inceleme kuyruğu, API önbelleği | ✓ |
| `credits.py` | Kademeli kredi, tavan, adil kullanım | ✓ (4 test) |
| `privacy.py` | TCKN checksum, IBAN, telefon, e-posta, plaka, kart, maskeleme | ✓ (3 test) |
| `sources.py` | Commons API (lisans filtresi, 429 geri çekilme), mevzuat PDF→madde, HF | ✓ (4 entegrasyon) |
| `imageclean.py` | SHA-256 + pHash, Laplacian bulanıklık, YOLO onarım, split sızıntı | ✓ (7 test) |
| `textclean.py` | 6 görev profili, MinHash dedupe, şema, PII, export | ✓ (9 test) |
| `export.py` | EVREN uyumlu ZIP + belgeler | ✓ (1 test) |
| `nvidia.py` | Opsiyonel istemci (önbellek/bütçe/retry) | anahtar yok → yerel yol test edildi |
| `evren_api.py` | Salt-okunur katalog kontrolü | anahtar var, uç 401 → zarif hata |
| `cli.py` | 12 komut | ✓ |
| `webapp.py` | Türkçe yerel arayüz | ✓ |

### 5.2 Test özeti

- **Birim testleri:** 25 (kredi, YOLO onarımı, duplikat, split sızıntısı, metin şeması, PII, export)
- **Entegrasyon testleri:** 4 (gerçek Commons API, gerçek mevzuat PDF, resumable indirme)
- **Tüm testler geçti** (ağ erişimi olan ortamda).

---

## 6. Pilot sonuçları

### 6.1 Metin — mevzuat korpusu (TAMAMLANDI)

| Ölçüt | Değer |
|---|---|
| Kaynak | mevzuat.gov.tr, 9 kanun resmî PDF |
| Madde | **4.429** |
| Duplikat | 0 |
| Türkçe oranı | %100 |
| Ortalama uzunluk | 707,9 karakter |
| PII | 0 bulgu |
| Split | 3920 / 165 / 344 |
| ZIP | 3,32 MB |
| Süre | 179 sn |
| Kredi tahmini | **35 CR** |

Sınıf dağılımı: ticaret 1523, medeni 1019, borçlar 646, ceza 344, ceza_usul 333,
kamu_personel 213, anayasa 165, iş 109, kat_mülkiyeti 77.

> Birinci koşuda 9 telefon + 7 kart **yanlış pozitifti** (PDF dipnot sütunu "3334353637"
> gibi bitisik rakam dizileri). `clean_legal_text` + Luhn + kart gruplama denetimi +
> "rakama gömülü mü" kontrolü eklendi → ikinci koşuda **0 bulgu**.

Ayrıntılı rapor: `reports/pilot_text.md`

### 6.2 Görsel — Türk mutfağı (Wikimedia Commons)

<!--PILOT_IMAGE-->

### 6.3 Performans düzeltmeleri (ölçülmüş)

Pilot sırasında üç gerçek hata bulundu ve düzeltildi:

| Sorun | Etki | Düzeltme | Sonuç |
|---|---|---|---|
| DB'deki `bytes_done` ile devam | Eksik/bozuk dosya, `FileNotFoundError` | Devam yalnızca diskteki `.part`'tan | Bozuk dosya 0 |
| Orijinal URL indirme | 40 MB dosyalar, 429 | `thumb.wikimedia.org` 1280px onizleme | 20 sn/görsel → **0,49 sn/görsel** |
| 429'da uzun `Retry-After` beklemesi | Tek dosya tüm koşuyu 185 sn kilitledi | Global hız kapısı (3 eşzamanlı, 0,35 sn aralık) + 8 sn üst sınır | Kilitlenme yok |

### 6.4 Ölçek değerlendirmesi (5K / 10K)

- **Metin:** kanun sayısı 9 → 60+ (mevzuat.gov.tr tüm kanunlar) ile 10K maddeye çıkarılabilir;
  hat doğrusal ölçeklenir (179 sn/4.4K → ~7 dk/10K). Disk < 50 MB.
- **Görsel:** 24 kategori ≈ 1.900 lisanslı aday veriyor. 5K için kategori sayısı 24 → 80+
  (ör. tüm Türkiye coğrafyası, mimari, ulaşım) gerekir. 0,49 sn/görsel → 5K ≈ 40 dk.
  Disk ≈ 5K × 200 KB ≈ 1 GB + ZIP.
- **RAM:** görsel hattı akış tabanlı; tepe bellek < 500 MB (16 GB'de rahat).
- **GPU:** hiçbir adımda gerekmedi (CPU yeterli).


---

## 7. Kaynak kullanımı ve sınırlar

- **Disk:** veri kökü `D:\EVREN-Data`; C: yalnızca kod. İndirme öncesi boş alan kontrolü yapılır.
- **RAM:** görsel işleme akış tabanlı (tek görsel bellekte); 16 GB'de rahat.
- **GPU:** hiç kullanılmadı. Tüm adımlar CPU'da. RTX 4050 yalnızca isteğe bağlı yerel
  ön etiketleme (YOLO) için ayrılmış; bu pilotta gerekmedi.
- **API:** 0 çağrı (anahtar yok).

### Bilinen sınırlar

1. Commons kategori gürültüsü: `Category:Simit` altında simitle ilgisiz fotoğraflar var.
   Araç başlık/açıklama anahtar kelime filtresi uygular (`label_confident`) ama bu kesin değil.
2. Mevzuat madde bölme regex tabanlı; bazı kanunlarda madde başlıkları yanlış bölünebilir.
3. PDF metin çıkarımı satır sonu/üstbilgi gürültüsü içerebilir (temizlenir ama tam değil).
4. Platform benzersizliği doğrulanamıyor (bkz. 1.3).
5. 5K/10K ölçek denenmedi; aynı hat üzerinde kanun sayısı ve Commons derinliği artırılarak
   çalışır, ancak gerçek ölçek ölçümü yapılmadı.
