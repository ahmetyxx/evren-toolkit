"""Hafif yerel web arayuzu (FastAPI + tek sayfa, harici JS/CDN yok).

Calistirma:  evren-web   (varsayilan http://127.0.0.1:8765)
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import credits, export, sources, textclean
from .config import settings
from .db import Store

app = FastAPI(title="EVREN Dataset Toolkit")
store = Store()


@app.get("/api/overview")
def overview():
    datasets = []
    for ds in store.list_datasets():
        counts = store.count_assets(ds["id"]) if ds["kind"] == "image" else {}
        datasets.append({**ds, "asset_status": counts,
                         "review_open": len(store.review_items(ds["id"]))})
    return {
        "datasets": datasets,
        "disk": {"data_root": settings.disk_free_gb(settings.data_root),
                 "C": settings.disk_free_gb("C:/"),
                 "D": settings.disk_free_gb("D:/") if Path("D:/").exists() else None},
        "api": store.api_stats(24),
        "candidates": sources.ranked_candidates(),
    }


@app.get("/api/datasets/{dataset_id}")
def dataset_detail(dataset_id: str):
    ds = store.get_dataset(dataset_id)
    if not ds:
        raise HTTPException(404, "Veri seti bulunamadi")
    assets = store.assets(dataset_id)
    from collections import Counter
    labels = Counter(a["label"] for a in assets if a["label"])
    splits = Counter(a["split"] for a in assets if a["split"])
    review = store.review_items(dataset_id)
    text_quality = None
    mf = settings.dataset_dir(dataset_id) / "manifest.json"
    if ds["kind"] == "text" and mf.exists():
        m = json.loads(mf.read_text(encoding="utf-8"))
        text_quality = {"kept": m.get("kept"), "task": m.get("task"),
                        "quality": m.get("quality", {}), "split_summary": m.get("split_summary"),
                        "classes": m.get("classes")}
        labels = Counter(m.get("quality", {}).get("labels", {}))
        splits = Counter({"manifest": m.get("kept", 0)})
    return {
        "dataset": ds,
        "assets": len(assets),
        "status": dict(Counter(a["status"] for a in assets)),
        "labels": dict(labels.most_common()),
        "splits": dict(splits),
        "review": review[:200],
        "review_total": len(review),
        "text_quality": text_quality,
        "estimate": credits.estimate(
            text_quality["kept"] if text_quality else sum(1 for a in assets if a["status"] == "keep"),
            labelled=(ds["kind"] == "text"), published=True).as_dict(),
        "sample": [{k: a[k] for k in ("path", "label", "status", "width", "height", "split")}
                   for a in assets[:24]],
    }


@app.get("/api/thumb")
def thumb(path: str):
    """Yerel bir gorselin kucuk onizlemesini dondurur (yol veri koku icinde olmali)."""
    from fastapi.responses import FileResponse
    p = Path(path).resolve()
    root = settings.work.resolve()
    if not str(p).startswith(str(root)) or not p.exists():
        raise HTTPException(404, "Gorsel bulunamadi")
    return FileResponse(str(p), media_type="image/jpeg")


@app.post("/api/datasets/{dataset_id}/review/{item_id}")
async def resolve_review(dataset_id: str, item_id: str, request: Request):
    body = await request.json()
    action = body.get("action")
    if action not in ("keep", "reject"):
        raise HTTPException(400, "Gecersiz islem")
    store.set_review_status(dataset_id, item_id, "resolved")
    store.upsert_asset(dataset_id, item_id, status=action)
    return {"ok": True}


@app.post("/api/export/{dataset_id}")
def do_export(dataset_id: str):
    ds = store.get_dataset(dataset_id)
    if not ds:
        raise HTTPException(404, "Veri seti bulunamadi")
    dataset_dir = settings.dataset_dir(dataset_id)
    if ds["kind"] == "image":
        manifest_path = dataset_dir / "clean_manifest.json"
        if not manifest_path.exists():
            raise HTTPException(409, "Temizlik adimi tamamlanmamis")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        classes = sorted(manifest.get("categories", {}).keys())
        est = credits.estimate(manifest["status"].get("keep", 0)).as_dict()
        zip_path = export.build_image_zip(dataset_dir, settings.exports, dataset_id, manifest, classes, est)
    else:
        manifest_path = dataset_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(409, "Manifest bulunamadi")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        est = credits.estimate(manifest.get("kept", 0), labelled=True).as_dict()
        zip_path = export.build_text_zip(dataset_dir, settings.exports, dataset_id, manifest, credit_info=est)
    return {"zip": str(zip_path), "size_mb": round(zip_path.stat().st_size / 1e6, 1), "estimate": est}


@app.post("/api/text/preview")
async def text_preview(request: Request):
    body = await request.json()
    path = Path(body["path"])
    if not path.exists():
        raise HTTPException(404, "Dosya yok")
    loaded = textclean.load_text_records(path, task=body.get("task"))
    records, dup = textclean.dedupe_texts(loaded["records"])
    rep = textclean.build_text_report(records, loaded["detected_task"] or "classification")
    return {"format": loaded["format"], "task": loaded["detected_task"],
            "duplicates": len(dup), "report": rep,
            "sample": [textclean.record_text(r, loaded["detected_task"] or "classification")[:400]
                       for r in records[:5]]}


@app.get("/", response_class=HTMLResponse)
def index():
    return HTML


HTML = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EVREN Dataset Toolkit</title>
<style>
:root{--bg:#0b1220;--panel:#121b2e;--line:#22304a;--txt:#e6eefc;--mut:#8ea3c4;--acc:#36d6a6;--warn:#f5b64b;--bad:#ef6b6b}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 ui-sans-serif,system-ui,"Segoe UI",sans-serif;background:var(--bg);color:var(--txt)}
header{padding:18px 24px;border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}
h1{font-size:18px;margin:0}header .sub{color:var(--mut);font-size:12px}
main{padding:20px 24px;display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}
.card h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--mut);margin:0 0 12px}
.kv{display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px dashed #1c2740}
.kv:last-child{border:0}.ok{color:var(--acc)}.warn{color:var(--warn)}.bad{color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #1c2740}
th{color:var(--mut);font-weight:600}
.bar{height:8px;background:#1b2742;border-radius:6px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;background:var(--acc)}
button{background:#1b2a44;color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:6px 10px;cursor:pointer}
button:hover{border-color:var(--acc)}
select,input{background:#0f1728;color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:6px 8px;width:100%}
small{color:var(--mut)}
#log{font:12px ui-monospace,monospace;color:var(--mut);white-space:pre-wrap;max-height:160px;overflow:auto}
</style></head><body>
<header><h1>EVREN Dataset Toolkit</h1><span class="sub">Yerel arayüz · yükleme/yayınlama kullanıcı kontrolünde</span></header>
<main>
 <section class="card"><h2>Sistem</h2><div id="sys"></div></section>
 <section class="card"><h2>Veri setleri</h2><div id="ds"></div></section>
 <section class="card"><h2>Seçili veri seti</h2><select id="pick2" onchange="detail()"></select>
   <div id="det" style="margin-top:10px"></div></section>
 <section class="card"><h2>Adaylar (puan /100)</h2><div id="cand"></div></section>
 <section class="card"><h2>ZIP oluştur</h2>
   <select id="pick"></select><p></p><button onclick="doExport()">Dışa aktar</button>
   <div id="log"></div></section>
 <section class="card" style="grid-column:1/-1"><h2>İnceleme kuyruğu</h2><div id="rev"><small>Veri seti seçin.</small></div></section>
</main>
<script>
const $=s=>document.querySelector(s);
async function j(u,o){const r=await fetch(u,o);if(!r.ok)throw new Error(await r.text());return r.json()}
function row(k,v,cls){return `<div class="kv"><span>${k}</span><b class="${cls||''}">${v}</b></div>`}
function bars(map,total){return Object.entries(map).map(([k,v])=>{
  const pct=total?Math.round(100*v/total):0;
  return `<div style="margin-bottom:6px"><div class="kv" style="border:0;padding:0"><span>${k}</span><b>${v} · ${pct}%</b></div><div class="bar"><i style="width:${pct}%"></i></div></div>`;
}).join('')}
async function load(){
 const d=await j('/api/overview');
 $('#sys').innerHTML=row('Veri kökü',d.disk.data_root+' GB boş','ok')
  +row('C: boş',d.disk.C+' GB',d.disk.C<20?'bad':'')
  +row('D: boş',(d.disk.D??'-')+' GB',d.disk.D&&d.disk.D>20?'ok':'')
  +row('API (24s)',`${d.api.calls||0} çağrı / ${d.api.ok||0} başarılı`)
  +row('Günlük tavan','100 CR (giriş hariç)');
 $('#ds').innerHTML=d.datasets.length?d.datasets.map(x=>`<div class="kv"><span>${x.title}</span><b>${x.kind==='image'?(x.asset_status.keep??0)+' tutulan':''}${x.review_open?' · '+x.review_open+' inceleme':''}</b></div>`).join(''):'<small>Henüz veri seti yok. CLI ile oluşturun.</small>';
 const opts=d.datasets.map(x=>`<option value="${x.id}">${x.title} (${x.kind})</option>`).join('');
 $('#pick').innerHTML=opts; $('#pick2').innerHTML=opts;
 $('#cand').innerHTML='<table><tr><th>Aday</th><th>Puan</th></tr>'+d.candidates.map(c=>`<tr><td>${c.title}<br><small>${c.kind} · ${c.license}</small></td><td class="${c.score_100>=75?'ok':c.score_100>=60?'warn':''}">${c.score_100}</td></tr>`).join('')+'</table>';
 if(d.datasets.length) detail();
}
async function detail(){
 const id=$('#pick2').value; if(!id) return;
 const d=await j('/api/datasets/'+id);
 const est=d.estimate, kept=est.unique_items;
 let html=row('Durum',Object.entries(d.status).map(([k,v])=>k+': '+v).join(' · ')||'-');
 html+=row('Tahmini kredi',est.total_cr+' CR (tavan '+est.capped_total_cr+')','ok');
 if(d.text_quality){
   html+=row('Görev',d.text_quality.task)+row('Tutulan',d.text_quality.kept)
    +row('Türkçe oranı',((d.text_quality.quality||{}).turkish_ratio??'-'))
    +row('PII',JSON.stringify((d.text_quality.quality||{}).privacy||{}));
 }
 html+='<h2 style="margin:14px 0 8px">Sınıf dağılımı</h2>'+bars(d.labels,kept);
 const imgs=(d.sample||[]).filter(a=>a.status==='keep').slice(0,8);
 if(imgs.length){
   html+='<h2 style="margin:14px 0 8px">Örnek görseller</h2><div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px">'
    +imgs.map(a=>`<img src="/api/thumb?path=${encodeURIComponent(a.path)}" style="width:100%;aspect-ratio:1;object-fit:cover;border-radius:6px" title="${a.label||''}">`).join('')
    +'</div>';
 }
 $('#det').innerHTML=html;
 const rev=(d.review||[]).slice(0,40);
 $('#rev').innerHTML=rev.length?('<table><tr><th>Öğe</th><th>Neden</th><th></th></tr>'+rev.map(r=>{
   const name=(r.item_id||'').split(/[\\\\/]/).pop();
   const thumb=(r.payload&&r.payload.path)?`<img src="/api/thumb?path=${encodeURIComponent(r.payload.path)}" style="width:56px;height:56px;object-fit:cover;border-radius:4px">`:'';
   return `<tr><td>${thumb} ${name}</td><td><small>${r.reason||''}</small></td>
   <td><button onclick="resolve('${id}','${r.item_id.replace(/'/g,"")}','keep')">Tut</button>
   <button onclick="resolve('${id}','${r.item_id.replace(/'/g,"")}','reject')">Ele</button></td></tr>`;
 }).join('')+'</table>'):'<small>Açık inceleme yok.</small>';
}
async function resolve(id,item,action){
 await j('/api/datasets/'+id+'/review/'+encodeURIComponent(item),{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action})});
 detail();
}
async function doExport(){
 const id=$('#pick').value; if(!id) return;
 $('#log').textContent='ZIP hazırlanıyor…';
 try{const r=await j('/api/export/'+id,{method:'POST'});
  $('#log').textContent=JSON.stringify(r,null,2);}catch(e){$('#log').textContent='Hata: '+e.message}
}
load();
</script></body></html>
"""


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    serve()
