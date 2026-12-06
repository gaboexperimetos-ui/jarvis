#!/usr/bin/env python3
"""vault-search.py — búsqueda léxica con citas exactas (ruta + línea) sobre el
Segundo Cerebro. Pensado para que un agente pueda citar sin inventar.

Diferencia con vault-rag.py: aquí cada resultado trae la **línea real** del
archivo donde está la coincidencia, no solo un fragmento sin coordenadas.
Mismo algoritmo BM25 (k1=1.5, b=0.75), mismos stems y stopwords en español,
sin dependencias nuevas (solo stdlib; orjson se usa si ya está instalado).

Uso:
  vault-search.py "consulta"                 top 5, solo el vault
  vault-search.py -k 8 "consulta"            top 8
  vault-search.py --json "consulta"          salida JSON con ruta/línea/extracto
  vault-search.py --only Estudio "consulta"  filtra por área, fuente o ruta
  vault-search.py --only "Horario.md" ...    (repetible y admite comas)
  vault-search.py --all-sources "consulta"   indexa también ~/Documentos,
                                             ~/proyectos/styp y ~/proyectos
  vault-search.py --rebuild "consulta"       ignora la caché y reindexa

Solo lectura: nunca escribe ni mueve nada dentro del vault. La única escritura
es su propia caché en ~/.hermes/cache/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import unicodedata
import zipfile
from collections import Counter
from html import unescape
from pathlib import Path

try:
    import orjson
except ImportError:  # opcional: solo acelera la caché
    orjson = None

HOME = Path.home()
DEFAULT_VAULT = HOME / "SegundoCerebro"
CONFIG = HOME / ".hermes" / "vault-rag.json"
CACHE_DIR = HOME / ".hermes" / "cache"
AREAS = ["Estudio", "Proyectos", "IA local", "WhatsApp", "Personal", "Bandeja de entrada"]

INDEX_VERSION = 1
TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".rst", ".org", ".csv"}
BINARY_SUFFIXES = {".pdf", ".docx", ".html", ".htm"}
MAX_BINARY_MB = 20
DEFAULT_EXCLUDES = [
    "node_modules", ".git", ".zig-cache", "zig-out", "target", "dist", "build",
    ".venv", "venv", "__pycache__", ".next", "site-packages", ".cache", ".npm",
]
STALE_RE = re.compile(r"(obsolet|deprecat|legacy|backup|\.bak|_old|/old/|archive)", re.I)

STOP = set(
    """de la que el en y a los se del las un por con no una su para es al lo como
    mas pero sus le ya o este si porque esta entre cuando muy sin sobre tambien me
    hasta hay donde quien desde todo nos durante todos uno les ni contra otros ese
    eso ante ellos e esto mi antes algunos que unos yo otro otras otra el tanto esa
    estos mucho quienes nada muchos cual poco ella estar estas algunas algo nosotros
    mis tu te ti tus ellas nosotras vosotros vosotras os mio mia mios mias tuyo tuya
    tuyos tuyas suyo suya suyos suyas nuestro nuestra nuestros nuestras vuestro
    vuestra vuestros vuestras esos esas estoy estas esta estamos estais estan este
    estes estemos esteis esten estare estaras estara estaremos estareis estaran
    estaria estarias estariamos estariais estarian estaba estabas estabamos estabais
    estaban estuve estuviste estuvo estuvimos estuvisteis estuvieron estuviera
    estuvieras estuvieramos estuvierais estuvieran estuviese estuvieses estuviesemos
    estuvieseis estuviesen estando estado estada estados estadas estad he has ha
    hemos habeis han haya hayas hayamos hayais hayan habre habras habra habremos
    habreis habran habria habrias habriamos habriais habrian habia habias habiamos
    habiais habian hube hubiste hubo hubimos hubisteis hubieron hubiera hubieras
    hubieramos hubierais hubieran hubiese hubieses hubiesemos hubieseis hubiesen
    habiendo habido habida habidos habidas soy eres es somos sois son sea seas
    seamos seais sean sere seras sera seremos sereis seran seria serias seriamos
    seriais serian era eras eramos erais eran fui fuiste fue fuimos fuisteis fueron
    fuera fueras fueramos fuerais fueran fuese fueses fuesemos fueseis fuesen siendo
    sido tengo tienes tiene tenemos teneis tienen tenga tengas tengamos tengais
    tengan tendre tendras tendra tendremos tendreis tendran tendria tendrias
    tendriamos tendriais tendrian tenia tenias teniamos teniais tenian tuve tuviste
    tuvo tuvimos tuvisteis tuvieron tuviera tuvieras tuvieramos tuvierais tuvieran
    tuviese tuvieses tuviesemos tuvieseis tuviesen teniendo tenido tenida tenidos
    tenidas tened""".split()
)


# ── texto ────────────────────────────────────────────────────────────────────

def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def stem_es(w: str) -> str:
    """Raíz ligera para español: une plurales y variantes de género."""
    if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 5 and w.endswith("e"):
        w = w[:-1]
    if len(w) > 5 and w[-1] in "oa":
        w = w[:-1]
    return w


def tokenize(text: str) -> list[str]:
    return [
        stem_es(w)
        for w in re.findall(r"[a-z0-9]+", norm(text))
        if len(w) > 1 and w not in STOP
    ]


def extract_text(path: Path) -> str:
    """Texto plano de md/txt/pdf/docx/html. Devuelve '' si no se puede."""
    suf = path.suffix.lower()
    try:
        if suf in TEXT_SUFFIXES:
            return path.read_text(encoding="utf-8", errors="replace")
        if suf == ".pdf":
            r = subprocess.run(
                ["pdftotext", "-q", "-enc", "UTF-8", str(path), "-"],
                capture_output=True, timeout=30,
            )
            return r.stdout.decode("utf-8", "replace")
        if suf == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            xml = re.sub(r"</w:(p|tr)>", "\n", xml)
            return unescape(re.sub(r"<[^>]+>", "", xml))
        if suf in (".html", ".htm"):
            raw = path.read_text(encoding="utf-8", errors="replace")
            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
            raw = re.sub(r"(?i)</(p|div|h[1-6]|li|tr|br)>", "\n", raw)
            return unescape(re.sub(r"<[^>]+>", " ", raw))
    except (OSError, subprocess.SubprocessError, zipfile.BadZipFile, KeyError):
        return ""
    return ""


def parse_note(path: Path, text: str) -> dict:
    """Título, etiquetas y cuerpo, conservando en qué línea empieza el cuerpo."""
    lines = text.splitlines()
    title, tags = path.stem, []
    body_start = 1  # línea (1-based) de la primera línea del cuerpo
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                for line in lines[1:i]:
                    s = line.strip()
                    if s.startswith("title:"):
                        title = s[6:].strip().strip('"').strip("'") or title
                    elif s.startswith("tags:"):
                        raw = s[5:].strip()
                        if raw.startswith("[") and raw.endswith("]"):
                            raw = raw[1:-1]
                        tags = [
                            x.strip().strip('"').strip("'").lstrip("#")
                            for x in raw.split(",")
                            if x.strip()
                        ]
                body_start = i + 2
                break
    body = "\n".join(lines[body_start - 1:])
    return {"stem": path.stem, "title": title, "tags": tags, "body": body,
            "body_start": body_start, "path": str(path)}


def chunk_body(body: str, base_line: int, target: int = 700) -> list[dict]:
    """Fragmentos = párrafos contiguos, con su rango de líneas real.

    Se corta en líneas en blanco o al pasar de `target` caracteres, siempre en
    un salto de línea, así que `line`/`end_line` apuntan al archivo original.
    """
    lines = body.splitlines()
    out: list[dict] = []
    heading = ""
    i, n = 0, len(lines)
    while i < n:
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue
        if re.match(r"^#{1,6}\s", stripped):
            heading = stripped
        start = i
        buf: list[str] = []
        size = 0
        while i < n and lines[i].strip():
            line = lines[i]
            if buf and size + len(line) > target:
                break
            buf.append(line)
            size += len(line) + 1
            i += 1
        out.append({
            "text": "\n".join(buf),
            "line": base_line + start,
            "end_line": base_line + i - 1,
            "heading": heading,
        })
    return out


# ── fuentes ──────────────────────────────────────────────────────────────────

def norm_source(s) -> dict:
    if isinstance(s, str):
        return {"name": Path(s).name, "path": s, "recursive": True,
                "weight": 1.0, "exclude": [], "suffixes": None}
    d = dict(s)
    d.setdefault("name", Path(d.get("path", "")).name)
    d.setdefault("recursive", True)
    d.setdefault("weight", 1.0)
    d.setdefault("exclude", [])
    d.setdefault("suffixes", None)
    return d


def load_sources(all_sources: bool) -> tuple[list[dict], int]:
    """Vault por defecto; el resto de fuentes de vault-rag.json con --all-sources."""
    cfg = {"max_kb": 512, "exclude_dirs": DEFAULT_EXCLUDES, "sources": []}
    if CONFIG.exists():
        try:
            raw = json.loads(CONFIG.read_text(encoding="utf-8"))
            if raw.get("max_kb"):
                cfg["max_kb"] = int(raw["max_kb"])
            if raw.get("exclude_dirs"):
                cfg["exclude_dirs"] = list(raw["exclude_dirs"])
            cfg["sources"] = [norm_source(s) for s in raw.get("sources", [])]
        except (OSError, ValueError) as e:
            print(f"vault-search: config inválida ({e})", file=sys.stderr)
    if all_sources and cfg["sources"]:
        return cfg["sources"], cfg["max_kb"]
    return [norm_source({"name": "vault", "path": str(DEFAULT_VAULT),
                         "recursive": False, "weight": 2.0,
                         "suffixes": [".md"]})], cfg["max_kb"]


def walk_files(root: Path, recursive: bool, excludes: set[str]):
    if not recursive:
        yield from root.iterdir()
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in excludes and not d.startswith(".")]
        base = Path(dirpath)
        for name in filenames:
            if not name.startswith("."):
                yield base / name


def collect(sources: list[dict], excludes_cfg: list[str], max_kb: int) -> list[tuple[Path, dict]]:
    entries: list[tuple[Path, dict]] = []
    seen: set[str] = set()
    for src in sorted(sources, key=lambda s: -s["weight"]):
        root = Path(src["path"]).expanduser()
        if not root.is_dir():
            continue
        excludes = set(excludes_cfg) | set(src.get("exclude", []))
        allowed = {s.lower() for s in (src.get("suffixes") or (TEXT_SUFFIXES | BINARY_SUFFIXES))}
        for p in walk_files(root, src["recursive"], excludes):
            try:
                if not p.is_file() or p.name.startswith("."):
                    continue
                suf = p.suffix.lower()
                if suf not in allowed or set(p.parts) & excludes:
                    continue
                size = p.stat().st_size
                if suf in TEXT_SUFFIXES and size > max_kb * 1024:
                    continue
                if suf in BINARY_SUFFIXES and size > MAX_BINARY_MB * 1024 * 1024:
                    continue
            except OSError:
                continue
            rp = str(p.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            entries.append((p, src))
    return entries


# ── índice ───────────────────────────────────────────────────────────────────

def signature(entries: list[tuple[Path, dict]]) -> str:
    h = hashlib.sha1()
    h.update(f"v{INDEX_VERSION}".encode())
    for p, src in sorted(entries, key=lambda e: str(e[0])):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{p}|{st.st_mtime_ns}|{st.st_size}|{src['weight']}\n".encode())
    return h.hexdigest()


def cache_path(sources: list[dict]) -> Path:
    key = hashlib.sha1("|".join(sorted(s["path"] for s in sources)).encode()).hexdigest()[:8]
    return CACHE_DIR / f"vault-search-index-{key}.json"


def build(entries: list[tuple[Path, dict]], max_kb: int) -> list[dict]:
    notes: list[dict] = []
    seen: set[str] = set()
    limit = max_kb * 1024
    for p, src in entries:
        text = extract_text(p)
        if not text.strip():
            continue
        text = text[:limit]
        h = hashlib.sha1(norm(text).encode("utf-8", "ignore")).hexdigest()
        if h in seen:
            continue
        seen.add(h)
        n = parse_note(p, text)
        n["source"] = src.get("name", "")
        n["source_weight"] = float(src["weight"]) * (0.4 if STALE_RE.search(str(p)) else 1.0)
        n["binary"] = p.suffix.lower() in BINARY_SUFFIXES
        head = tokenize(n["title"]) * 3 + tokenize(" ".join(n["tags"])) * 2
        chunks = []
        for c in chunk_body(n["body"], n["body_start"]):
            toks = head + tokenize(c["heading"]) + tokenize(c["text"])
            chunks.append({
                "tf": dict(Counter(toks)),
                "len": len(toks) or 1,
                "line": c["line"],
                "end_line": c["end_line"],
                "heading": c["heading"],
                "text": c["text"],
            })
        if not chunks:
            chunks = [{"tf": dict(Counter(head)), "len": len(head) or 1,
                       "line": n["body_start"], "end_line": n["body_start"],
                       "heading": "", "text": n["body"]}]
        n["chunks"] = chunks
        notes.append(n)
    return notes


def load_index(sources: list[dict], rebuild: bool, max_kb: int) -> list[dict]:
    entries = collect(sources, DEFAULT_EXCLUDES, max_kb)
    sig = signature(entries)
    cache = cache_path(sources)
    if not rebuild and cache.exists():
        try:
            raw = orjson.loads(cache.read_bytes()) if orjson else json.loads(cache.read_text(encoding="utf-8"))
            if raw.get("signature") == sig:
                return raw["notes"]
        except (OSError, ValueError, KeyError):
            pass
    notes = build(entries, max_kb)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        data = {"signature": sig, "notes": notes}
        if orjson:
            cache.write_bytes(orjson.dumps(data))
        else:
            cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return notes


def area_map(notes: list[dict]) -> dict[str, list[str]]:
    """Nota -> áreas, leyendo los wikilinks de Estudio.md, Proyectos.md, etc."""
    skip = set(AREAS) | {"Inicio", "README"}
    names = {n["stem"] for n in notes}
    area_of: dict[str, list[str]] = {}
    for area in AREAS:
        p = DEFAULT_VAULT / f"{area}.md"
        if not p.exists():
            continue
        for t in re.findall(r"\[\[([^\]|#]+)", p.read_text(encoding="utf-8", errors="replace")):
            t = t.strip().split("/")[-1]
            if t.endswith(".md"):
                t = t[:-3]
            if t in names and t not in skip:
                area_of.setdefault(t, []).append(area)
    return area_of


# ── puntuación ───────────────────────────────────────────────────────────────

def score_chunks(notes: list[dict], query: list[str], k1: float = 1.5, b: float = 0.75):
    """BM25 sobre fragmentos. Devuelve (score, i_nota, j_chunk, idf por término)."""
    rows = [(i, j, c["len"], c["tf"]) for i, n in enumerate(notes) for j, c in enumerate(n["chunks"])]
    if not rows:
        return [], {}
    total = len(rows)
    df = Counter()
    for _, _, _, tf in rows:
        df.update(tf.keys())
    avg = sum(r[2] for r in rows) / total
    idf = {
        w: math.log(1 + (total - df[w] + 0.5) / (df[w] + 0.5))
        for w in query if df.get(w)
    }
    out = []
    for i, j, ln, tf in rows:
        s = 0.0
        for w in query:
            f = tf.get(w, 0)
            if not f:
                continue
            s += idf[w] * (f * (k1 + 1)) / (f + k1 * (1 - b + b * ln / (avg or 1)))
        if s > 0:
            out.append((s * float(notes[i].get("source_weight", 1.0)), i, j))
    return out, idf


def best_line(chunk: dict, query: list[str], idf: dict) -> tuple[int, float]:
    """Línea del fragmento con más peso de la consulta (1-based)."""
    lines = chunk["text"].splitlines() or [""]
    best_off, best_score = 0, -1.0
    for off, line in enumerate(lines):
        toks = set(tokenize(line))
        s = sum(idf.get(w, 0.0) for w in query if w in toks)
        if s > best_score:
            best_off, best_score = off, s
    return chunk["line"] + best_off, best_score


def clip(text: str, query: list[str], limit: int = 280) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    low = norm(text)
    hits = [p for w in query if (p := low.find(w)) >= 0]
    pos = min(hits) if hits else 0
    start = max(0, pos - limit // 3)
    if start + limit > len(text):
        start = len(text) - limit
    frag = text[start:start + limit].strip()
    return ("…" if start > 0 else "") + frag + "…"


def matches_only(note: dict, areas: list[str], values: list[str]) -> bool:
    if not values:
        return True
    n_areas = {norm(a) for a in areas}
    n_src = norm(note.get("source", ""))
    n_path = norm(note["path"])
    for v in values:
        nv = norm(v.strip())
        if not nv:
            continue
        if nv in n_areas or nv == n_src or nv in n_path:
            return True
    return False


def search(notes: list[dict], areas_of: dict[str, list[str]], query_text: str,
           k: int, only: list[str]) -> list[dict]:
    query = tokenize(query_text)
    if not query:
        return []

    # una palabra de la consulta que sea el título de una nota manda
    words = set(re.findall(r"[a-z0-9]+", norm(query_text)))
    pinned = {i for i, n in enumerate(notes) if norm(n["stem"]) in words}

    keep = [
        i for i, n in enumerate(notes)
        if matches_only(n, areas_of.get(n["stem"], []), only)
    ]
    sub = [notes[i] for i in keep]
    if not sub:
        return []

    scored, idf = score_chunks(sub, query)
    best: dict[int, tuple[float, int]] = {}
    for s, i, j in scored:
        if s > best.get(i, (0.0, -1))[0]:
            best[i] = (s, j)

    # las notas "pineadas" siempre entran, con un fragmento válido
    for local_i, global_i in enumerate(keep):
        if global_i in pinned and local_i not in best:
            best[local_i] = (1.0, 0)

    order = sorted(best, key=lambda i: (keep[i] in pinned, best[i][0]), reverse=True)
    results: list[dict] = []
    seen_paths: set[str] = set()
    for i in order:
        if len(results) >= k:
            break
        n = sub[i]
        if n["path"] in seen_paths:
            continue
        score, j = best[i]
        chunk = n["chunks"][min(j, len(n["chunks"]) - 1)]
        line, _ = best_line(chunk, query, idf)
        excerpt = clip(chunk["text"], query)
        if not excerpt:
            excerpt = clip(n["body"], query)
        seen_paths.add(n["path"])
        n_areas = areas_of.get(n["stem"], [])
        results.append({
            "rank": len(results) + 1,
            "title": n["title"],
            "path": n["path"],
            "line": line,
            "end_line": chunk["end_line"],
            "excerpt": excerpt,
            "section": re.sub(r"^#+\s*", "", chunk["heading"]) if chunk["heading"] else "",
            "score": round(float(score), 3),
            "areas": n_areas,
            "tags": n["tags"],
            "source": n.get("source", ""),
            "link": f"[[{n['stem']}|{n['title']}]]" if n.get("source") == "vault" else None,
            "binary": bool(n.get("binary")),
        })
    return results


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Búsqueda BM25 con ruta y línea exacta sobre el Segundo Cerebro"
    )
    ap.add_argument("query", nargs="*", help="consulta")
    ap.add_argument("-k", "--top", type=int, default=5, help="número de resultados (5)")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    ap.add_argument("--only", action="append", default=[],
                    help="filtra por área, fuente o subcadena de ruta (repetible o con comas)")
    ap.add_argument("--all-sources", action="store_true",
                    help="indexa también el resto de fuentes de vault-rag.json")
    ap.add_argument("--rebuild", action="store_true", help="ignora la caché y reindexa")
    args = ap.parse_args()

    query_text = " ".join(args.query).strip()
    if not query_text:
        print("vault-search: consulta vacía", file=sys.stderr)
        return 2

    only = [v.strip() for chunk in args.only for v in chunk.split(",") if v.strip()]
    sources, max_kb = load_sources(args.all_sources)
    notes = load_index(sources, args.rebuild, max_kb)
    if not notes:
        print("vault-search: no hay notas que indexar", file=sys.stderr)
        return 1

    results = search(notes, area_map(notes), query_text, max(1, args.top), only)

    if args.json:
        payload = {
            "query": query_text,
            "k": args.top,
            "only": only or None,
            "scope": "all" if args.all_sources else "vault",
            "count": len(results),
            "results": results,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not results:
        print("Sin coincidencias.")
        return 0
    for r in results:
        a = ", ".join(r["areas"]) or "—"
        print(f"{r['rank']}) {r['title']}  ({r['score']})")
        loc = f"{r['path']}:{r['line']}"
        if r["end_line"] > r["line"]:
            loc += f"-{r['end_line']}"
        extra = " · texto extraído" if r["binary"] else ""
        print(f"   {loc}{extra}")
        print(f"   área: {a} · fuente: {r['source']}")
        if r["section"]:
            print(f"   sección: {r['section']}")
        print(f"   {r['excerpt']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
