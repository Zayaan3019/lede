"""Calibrate the clustering thresholds on live data.

1. Sample cross-outlet item pairs from the database, stratified by cosine
   similarity (bge-small-en-v1.5) into bands from 0.60 to 1.00.
2. Label each pair "same event or not" with a stronger LLM than the one used
   in production adjudication.
3. Report, per band, the share of same-event pairs, with and without the
   key-term overlap guard, and the precision/recall of candidate thresholds.

    python -m scripts.calibrate --per-band 30 --out scripts/calibration.json
"""
from __future__ import annotations

import argparse
import json
import random

from lede import db
from lede.pipeline import llm
from lede.textutil import key_terms, term_overlap

BANDS = [(0.60, 0.70), (0.70, 0.74), (0.74, 0.78), (0.78, 0.82), (0.82, 0.86), (0.86, 0.90), (0.90, 1.01)]
LABEL_MODELS = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash"]

SYSTEM = ("You label pairs of news reports for a deduplication benchmark. Answer 'same' only if both "
          "reports are about the same specific news event (same incident, announcement, decision, match, "
          "release or ongoing development thereof). Same topic, same person or same country is not enough; "
          "a different incident of the same kind is NOT the same event.")


def sample_pairs(per_band: int, seed: int = 7) -> list[dict]:
    rows = db.fetch_all("""
        WITH a AS (SELECT i.id, i.title, i.body, i.embedding, s.name AS src, i.published_at FROM items i
                   JOIN sources s ON s.id=i.source_id WHERE i.embedding IS NOT NULL)
        SELECT a.id AS a_id, b.id AS b_id, a.title AS a_title, b.title AS b_title,
               left(a.body, 220) AS a_body, left(b.body, 220) AS b_body, a.src AS a_src, b.src AS b_src,
               1 - (a.embedding <=> b.embedding) AS sim
        FROM a JOIN a b ON a.id < b.id AND a.src <> b.src
             AND abs(extract(epoch FROM a.published_at - b.published_at)) < 36*3600
        WHERE 1 - (a.embedding <=> b.embedding) >= 0.60""")
    rng = random.Random(seed)
    out = []
    for lo, hi in BANDS:
        band = [r for r in rows if lo <= r["sim"] < hi]
        rng.shuffle(band)
        out += band[:per_band]
        print(f"band {lo:.2f}-{hi:.2f}: {len(band)} pairs available, sampled {min(per_band, len(band))}")
    return out


def label(pairs: list[dict]) -> None:
    schema = {"type": "object", "properties": {"labels": {"type": "array", "items": {
        "type": "object", "properties": {"pair": {"type": "integer"}, "same": {"type": "boolean"}},
        "required": ["pair", "same"]}}}, "required": ["labels"]}
    for start in range(0, len(pairs), 15):
        chunk = pairs[start:start + 15]
        prompt = "\n\n".join(
            f"PAIR {start + k}\nA ({p['a_src']}): {p['a_title']}. {p['a_body']}\n"
            f"B ({p['b_src']}): {p['b_title']}. {p['b_body']}" for k, p in enumerate(chunk))
        prompt += '\n\nReturn JSON {"labels": [{"pair": <number>, "same": true|false}]}, one per pair.'
        data = None
        for model in LABEL_MODELS:
            try:
                data, *_ = llm._gemini(model, SYSTEM, prompt, schema)
                break
            except Exception as exc:  # try the next labeller
                print("  labeller", model, "failed:", str(exc)[:100])
        for d in (data or {}).get("labels", []):
            idx = int(d["pair"])
            if 0 <= idx < len(pairs):
                pairs[idx]["same"] = bool(d["same"])
        print(f"labelled {min(start + 15, len(pairs))}/{len(pairs)}")


def report(pairs: list[dict]) -> dict:
    labelled = [p for p in pairs if "same" in p]
    for p in labelled:
        p["overlap"] = term_overlap(key_terms(f"{p['a_title']} {p['a_body']}"),
                                    key_terms(f"{p['b_title']} {p['b_body']}"))
    bands = []
    for lo, hi in BANDS:
        b = [p for p in labelled if lo <= p["sim"] < hi]
        g = [p for p in b if p["overlap"] >= 0.2]
        bands.append({"band": f"{lo:.2f}-{min(hi, 1):.2f}", "n": len(b),
                      "same_rate": round(sum(p["same"] for p in b) / len(b), 3) if b else None,
                      "n_with_overlap": len(g),
                      "same_rate_with_overlap": round(sum(p["same"] for p in g) / len(g), 3) if g else None})
    thresholds = []
    positives = sum(p["same"] for p in labelled)
    for t in [0.74, 0.76, 0.78, 0.80, 0.82, 0.84, 0.86]:
        for guard in (0.0, 0.2):
            pred = [p for p in labelled if p["sim"] >= t and p["overlap"] >= guard]
            tp = sum(p["same"] for p in pred)
            thresholds.append({"threshold": t, "overlap_guard": guard, "predicted": len(pred),
                               "precision": round(tp / len(pred), 3) if pred else None,
                               "recall_in_sample": round(tp / positives, 3) if positives else None})
    return {"n_labelled": len(labelled), "bands": bands, "thresholds": thresholds}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-band", type=int, default=30)
    ap.add_argument("--out", default="scripts/calibration.json")
    args = ap.parse_args()
    pairs = sample_pairs(args.per_band)
    label(pairs)
    res = report(pairs)
    print(json.dumps(res, indent=2))
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res | {"pairs": [{k: p[k] for k in ("a_title", "b_title", "a_src", "b_src", "sim", "same",
                                                      "overlap") if k in p} for p in pairs]},
                  f, indent=1, default=float)


if __name__ == "__main__":
    main()
