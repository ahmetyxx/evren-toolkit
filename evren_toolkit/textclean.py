"""Metin veri seti hazirlama ve kalite kontrolu.

Desteklenen gorev profilleri (EVREN NLP kayit tablosu ile uyumlu):
  * classification  -> text + label/labels
  * ner             -> text + entities [{start,end,label}]
  * instruction     -> messages [{role,content}]  (SFT)
  * rag             -> question + context[] + answer
  * tool_calling    -> messages + tools[]
  * pretrain        -> text

Kayit bicimi (kanonik JSONL): her satir bir JSON nesnesi.
EVREN kayit tablosu; JSONL/CSV/TSV/Parquet/Excel/SQLite/JSON/TXT kabul eder.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict

import numpy as np
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

TASKS = {"classification", "ner", "instruction", "rag", "tool_calling", "pretrain"}

TR_CHARS = set("çğıöşüÇĞİÖŞÜ")
TR_STOPWORDS = {
    "ve", "bir", "bu", "ile", "için", "olarak", "daha", "çok", "ancak", "veya", "gibi",
    "kadar", "sonra", "önce", "de", "da", "ki", "mi", "ne", "her", "tüm", "olan", "olduğu",
    "yapılan", "hakkında", "üzerine", "göre", "arasında", "değil", "var", "yok",
}

TASK_SCHEMA = {
    "classification": {"required": [("text", str)], "optional": [("label", str), ("labels", list)]},
    "ner": {"required": [("text", str), ("entities", list)], "optional": []},
    "instruction": {"required": [("messages", list)], "optional": [("system", str)]},
    "rag": {"required": [("question", str), ("answer", str)], "optional": [("context", list)]},
    "tool_calling": {"required": [("messages", list), ("tools", list)], "optional": []},
    "pretrain": {"required": [("text", str)], "optional": []},
}


# ------------------------------------------------------------------ normalizasyon

def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00ad", "").replace("\ufeff", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def text_sha(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ istatistik / dil

def text_stats(text: str) -> dict:
    words = text.split()
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    return {
        "chars": len(text),
        "words": len(words),
        "sentences": len(sentences),
        "avg_word_len": round(sum(len(w) for w in words) / max(len(words), 1), 2),
        "unique_word_ratio": round(len({w.lower() for w in words}) / max(len(words), 1), 3),
        "non_ascii_ratio": round(sum(1 for ch in text if ord(ch) > 127) / max(len(text), 1), 4),
    }


def is_probably_turkish(text: str) -> bool:
    if not text.strip():
        return False
    words = [w.strip(".,;:!?()[]\"'").lower() for w in text.split()]
    hits = sum(1 for w in words if w in TR_STOPWORDS)
    tr_char = sum(1 for ch in text if ch in TR_CHARS)
    return hits >= max(1, len(words) * 0.03) or tr_char / max(len(text), 1) > 0.003


# ------------------------------------------------------------------ yakin kopya (MinHash)

def _shingles(text: str, k: int = 5, cap: int = 3000) -> set[str]:
    words = re.findall(r"\w+", text.lower())
    if len(words) < k:
        return {" ".join(words)} if words else set()
    if len(words) > cap:
        step = len(words) / cap
        words = [words[int(i * step)] for i in range(cap)]
    return {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}


# Evrensel hashleme parametreleri (sabit tohum → tekrarlanabilir imzalar)
# 32-bit shingle hash + 31-bit asal sayi: tum ara carpimlar uint64 icinde kalir.
_MH_P = (1 << 31) - 1
_rng = np.random.default_rng(7)
_MH_A = _rng.integers(1, _MH_P, size=64, dtype=np.uint64)
_MH_B = _rng.integers(0, _MH_P, size=64, dtype=np.uint64)


def _minhash(shingles: set[str]) -> list[int]:
    """Tek gecisli SHA-1 + vektorize evrensel hash → 64 boyutlu imza.

    Onceki surum her shingle icin 64 kez sha1 hesapliyordu; bu, 4K kayitlik
    korpusta dakikalar suruyordu. Bu surum shingle basina 1 sha1 yapar ve
    imzalari numpy ile uretir (yaklasik 30-50x hizli).
    """
    if not shingles:
        return [0] * 64
    hashes = np.fromiter(
        (int(hashlib.sha1(s.encode()).hexdigest()[:8], 16) for s in shingles),
        dtype=np.uint64, count=len(shingles))
    products = (hashes[None, :] * _MH_A[:, None] + _MH_B[:, None]) % np.uint64(_MH_P)
    return [int(x) for x in products.min(axis=1)]


def _sig_similarity(a: list[int], b: list[int]) -> float:
    return sum(1 for x, y in zip(a, b) if x == y) / max(len(a), 1)


def dedupe_texts(items: list[dict], text_key: str = "text", threshold: float = 0.8) -> tuple[list[dict], list[dict]]:
    """SHA-256 birebir + MinHash yakin kopya tespiti. Ilk gorulen tutulur."""
    seen: dict[str, str] = {}
    buckets: dict[str, list[tuple[str, list[int]]]] = defaultdict(list)
    report: list[dict] = []
    for it in items:
        text = it.get(text_key) or ""
        sha = text_sha(text)
        if sha in seen:
            it["status"] = "duplicate"
            it["duplicate_of"] = seen[sha]
            report.append({"id": it.get("id"), "duplicate_of": seen[sha], "type": "exact"})
            continue
        seen[sha] = it.get("id")
        if it.get("status") in ("reject",):
            continue
        sig = _minhash(_shingles(text))
        # ilk 12 elemanla kova
        key = ":".join(map(str, sig[:6]))
        found = None
        for cand_key in (key,) + tuple(f"{key[:-1]}{d}" for d in "0123456789abcdef"):
            for other_id, other_sig in buckets.get(cand_key, []):
                if _sig_similarity(sig, other_sig) >= threshold:
                    found = other_id
                    break
            if found:
                break
        if found:
            it["status"] = "duplicate"
            it["duplicate_of"] = found
            report.append({"id": it.get("id"), "duplicate_of": found, "type": "near"})
            continue
        buckets[key].append((it.get("id"), sig))
    return items, report


# ------------------------------------------------------------------ yukleme

def detect_format(records: list[dict]) -> str | None:
    if not records:
        return None
    sample = records[0]
    keys = set(sample)
    if "messages" in keys and "tools" in keys:
        return "tool_calling"
    if "messages" in keys:
        return "instruction"
    if "question" in keys and "answer" in keys:
        return "rag"
    if "entities" in keys and "text" in keys:
        return "ner"
    if "text" in keys and ({"label", "labels"} & keys):
        return "classification"
    if "instruction" in keys and "output" in keys:
        return "instruction"
    if "text" in keys:
        return "pretrain"
    return None


def coerce_record(raw: dict, ordinal: int, source: str = "") -> dict:
    rec = dict(raw)
    rec.setdefault("id", f"rec-{ordinal:06d}")
    rec.setdefault("source", source)
    text = rec.get("text")
    if text is not None:
        rec["text"] = normalize_text(str(text))
    if "label" in rec and isinstance(rec["label"], str) and "|" in rec["label"]:
        rec["labels"] = [s.strip() for s in rec["label"].split("|") if s.strip()]
    return rec


def _read_jsonl(path: Path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8-sig") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out


def _read_json(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in ("data", "records", "items", "rows"):
            if isinstance(data.get(key), list):
                return [d for d in data[key] if isinstance(d, dict)]
        return [data]
    return []


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.DictReader(f, dialect=dialect))
    return [dict(r) for r in rows]


def load_text_records(path: Path, task: str | None = None, source: str = "") -> dict:
    ext = path.suffix.lower()
    if ext in (".jsonl", ".ndjson"):
        raw = _read_jsonl(path)
    elif ext == ".json":
        raw = _read_json(path)
    elif ext in (".csv", ".tsv"):
        raw = _read_csv(path)
    elif ext == ".parquet":
        import pandas as pd
        raw = pd.read_parquet(path).to_dict("records")
    elif ext in (".xlsx", ".xls"):
        import pandas as pd
        raw = pd.read_excel(path).to_dict("records")
    elif ext in (".txt", ".md"):
        text = normalize_text(path.read_text(encoding="utf-8", errors="replace"))
        raw = [{"text": text}]
    else:
        raise ValueError(f"Desteklenmeyen metin formati: {ext}")
    records = [coerce_record(r, i, source or str(path)) for i, r in enumerate(raw)]
    detected = task or detect_format(records)
    return {"format": ext, "detected_task": detected, "records": records}


# ------------------------------------------------------------------ dogrulama

def validate_record(rec: dict, task: str) -> list[str]:
    problems: list[str] = []
    spec = TASK_SCHEMA.get(task)
    if not spec:
        return [f"bilinmeyen-gorev:{task}"]
    for key, typ in spec["required"]:
        if key not in rec or rec[key] is None:
            problems.append(f"eksik-alan:{key}")
        elif not isinstance(rec[key], typ):
            problems.append(f"tip-hatasi:{key}")
    if task in ("classification",):
        if not rec.get("label") and not rec.get("labels"):
            problems.append("eksik-etiket")
    if task == "ner":
        entities = rec.get("entities") or []
        for e in entities:
            if not all(k in e for k in ("start", "end", "label")):
                problems.append("ner-eksik-alan")
                continue
            if e["start"] < 0 or e["end"] > len(rec.get("text", "")) or e["start"] >= e["end"]:
                problems.append("ner-gecersiz-aralik")
    if task in ("instruction", "tool_calling"):
        msgs = rec.get("messages") or []
        if not msgs:
            problems.append("bos-messages")
        if not any(m.get("role") == "assistant" for m in msgs if isinstance(m, dict)):
            problems.append("asistan-yaniti-yok")
        for m in msgs:
            if not isinstance(m, dict) or "role" not in m or "content" not in m:
                problems.append("mesaj-semasi")
                break
    if task == "rag" and not rec.get("context") and not rec.get("answer"):
        problems.append("baglamsiz-rag")
    return problems


def record_text(rec: dict, task: str) -> str:
    if task in ("classification", "pretrain", "ner"):
        return rec.get("text") or ""
    if task == "rag":
        return " ".join([rec.get("question", ""), rec.get("answer", "")])
    if task in ("instruction", "tool_calling"):
        return " ".join(str(m.get("content", "")) for m in rec.get("messages", []) if isinstance(m, dict))
    return json.dumps(rec, ensure_ascii=False)


def build_text_report(records: list[dict], task: str, min_chars: int = 20, max_chars: int = 20000) -> dict:
    from .privacy import scan_text, summarize

    labels: Counter = Counter()
    issues: list[dict] = []
    privacy_hits: Counter = Counter()
    charset = Counter()
    for rec in records:
        if rec.get("status") in ("duplicate", "reject"):
            continue
        text = record_text(rec, task)
        problems = validate_record(rec, task)
        stats = text_stats(text)
        if stats["chars"] < min_chars:
            problems.append("cok-kisa")
        if stats["chars"] > max_chars:
            problems.append("cok-uzun")
        if text and not is_probably_turkish(text) and task != "pretrain":
            problems.append("turkce-degil-olabilir")
        if problems:
            rec["status"] = "review"
            rec["issues"] = problems
            issues.append({"id": rec.get("id"), "problems": problems})
        if rec.get("label"):
            labels[str(rec["label"])] += 1
        for lab in rec.get("labels") or []:
            labels[str(lab)] += 1
        priv = summarize(scan_text(text))
        if priv["level"] != "none":
            rec["privacy"] = priv
            for k, v in priv["counts"].items():
                privacy_hits[k] += v
            if priv["level"] == "high":
                rec["status"] = "review"
                issues.append({"id": rec.get("id"), "problems": [f"kisisel-veri:{','.join(priv['counts'])}"]})
        charset.update(text)

    kept = [r for r in records if r.get("status") not in ("duplicate", "reject")]
    from .imageclean import class_balance
    return {
        "task": task,
        "total": len(records),
        "kept": len(kept),
        "duplicates": sum(1 for r in records if r.get("status") == "duplicate"),
        "review": sum(1 for r in records if r.get("status") == "review"),
        "issues": issues[:300],
        "labels": dict(labels.most_common()),
        "class_balance": class_balance(labels),
        "privacy": dict(privacy_hits),
        "avg_chars": round(sum(len(record_text(r, task)) for r in kept) / max(len(kept), 1), 1),
        "turkish_ratio": round(sum(1 for r in kept if is_probably_turkish(record_text(r, task))) / max(len(kept), 1), 3),
    }


# ------------------------------------------------------------------ disa aktarma

def write_jsonl(path: Path, records: Iterable[dict], task: str, split: str | None = None) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for rec in records:
            if rec.get("status") in ("duplicate", "reject"):
                continue
            if split and rec.get("split") != split:
                continue
            out = {k: v for k, v in rec.items() if k not in ("status", "issues", "_sig", "duplicate_of")}
            out["task"] = task
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
            n += 1
    return n


def split_records(records: list[dict], ratios: tuple[float, float, float] = (0.9, 0.05, 0.05),
                  seed: int = 42) -> dict[str, str]:
    """Sizintisiz bolme: ayni kaynak/kunye grubunu tek kumeye koyar."""
    import random
    rnd = random.Random(seed)
    groups: dict[str, list[str]] = defaultdict(list)
    for rec in records:
        if rec.get("status") in ("duplicate", "reject"):
            continue
        key = rec.get("group") or rec.get("law_no") or rec.get("source") or "all"
        groups[str(key)].append(rec.get("id"))
    keys = list(groups)
    rnd.shuffle(keys)
    total = sum(len(v) for v in groups.values())
    targets = {"train": ratios[0] * total, "validation": ratios[1] * total, "test": ratios[2] * total}
    counts = {k: 0 for k in targets}
    out: dict[str, str] = {}
    for k in keys:
        split = max(targets, key=lambda s: targets[s] - counts[s])
        for rid in groups[k]:
            out[rid] = split
        counts[split] += len(groups[k])
    return out


def export_text_dataset(records: list[dict], task: str, out_dir: Path,
                        ratios: tuple[float, float, float] = (0.9, 0.05, 0.05)) -> dict:
    """JSONL (bolmelere ayrilmis) + CSV + Parquet + dataset card uretir."""
    import pandas as pd

    split_map = split_records(records, ratios)
    for rec in records:
        rec["split"] = split_map.get(rec.get("id"), "unassigned")
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split in ("train", "validation", "test"):
        counts[split] = write_jsonl(out_dir / f"{split}.jsonl", records, task, split)

    kept = [r for r in records if r.get("status") not in ("duplicate", "reject")]
    rows = []
    for r in kept:
        rows.append({
            "id": r.get("id"), "task": task, "split": r.get("split"),
            "text": record_text(r, task),
            "label": r.get("label") or ("|".join(r.get("labels") or []) if r.get("labels") else None),
            "source": r.get("source"), "license": r.get("license"),
        })
    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "all.csv", index=False, encoding="utf-8")
    try:
        df.to_parquet(out_dir / "all.parquet", index=False)
    except Exception:
        pass
    return {"counts": counts, "kept": len(kept), "split_map": split_map}
