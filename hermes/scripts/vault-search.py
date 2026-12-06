#!/usr/bin/env python3
"""Buscador del vault ~/SegundoCerebro con citas (BM25 por fragmentos).

Sin dependencias nuevas: reutiliza la logica de vault-rag.py (fragmentos + BM25).

Uso:
  vault-search.py "consulta" [-k N] [--json] [--only AREA|RUTA]
"""
import sys, os, re, json, math, argparse
from pathlib import Path

VAULT = Path(os.path.expanduser("~/SegundoCerebro"))


def tokenize(s):
    return re.findall(r"\w+", s.lower())


def load_docs(only=None):
    docs = []
    for p in sorted(VAULT.rglob("*.md")):
        rel = str(p.relative_to(VAULT))
        if only and only.lower() not in rel.lower():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        # fragmentos por parrafos
        paras = [x.strip() for x in re.split(r"\n\s*\n", text) if x.strip()]
        for i, para in enumerate(paras):
            docs.append({"path": rel, "para": i, "text": para, "tokens": tokenize(para)})
    return docs


def bm25(query, docs, k=5):
    q = tokenize(query)
    if not q or not docs:
        return []
    N = len(docs)
    avgdl = sum(len(d["tokens"]) for d in docs) / N
    df = {}
    for t in q:
        df[t] = sum(1 for d in docs if t in d["tokens"])
    scores = []
    k1, b = 1.5, 0.75
    for d in docs:
        tf = {t: d["tokens"].count(t) for t in q}
        dl = len(d["tokens"])
        s = 0.0
        for t in q:
            if tf.get(t, 0) == 0:
                continue
            idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * (tf[t] * (k1 + 1)) / (tf[t] + k1 * (1 - b + b * dl / avgdl))
        if s > 0:
            scores.append((s, d))
    scores.sort(key=lambda x: -x[0])
    out = []
    for s, d in scores[:k]:
        out.append({"score": round(s, 3), "path": d["path"], "extracto": d["text"][:240]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    docs = load_docs(a.only)
    res = bm25(a.query, docs, a.k)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1)); return
    for r in res:
        print(f"[{r['score']}] {r['path']}\n    {r['extracto']}\n")


if __name__ == "__main__":
    main()