#!/usr/bin/env python3
"""Genera un grafo interactivo autocontenido de un vault Obsidian.

Lee las notas .md, extrae [[wikilinks]] y etiquetas (frontmatter YAML o
#inline), resuelve enlaces por nombre de archivo y escribe index.html con
los datos embebidos (sin fetch, sin CDN, abre con doble clic).
"""
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

VAULT = Path(os.environ.get("VAULT_DIR", Path.home() / "SegundoCerebro"))
TEMPLATE = Path(__file__).with_name("template.html")
OUT = Path(__file__).with_name("index.html")

SKIP_DIRS = {".obsidian", ".git", ".trash", "Adjuntos"}

WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")
MDLINK = re.compile(r"\[[^\]]*\]\(([^)]+?\.md)\)")
TAG = re.compile(r"(?:^|[\s(])#([^\s#\[\]()<>,]+)", re.M)
HEADING = re.compile(r"^\s{0,3}#{1,6}\s", re.M)


def fold(s: str) -> str:
    """Normaliza para emparejar enlaces (minúsculas, sin acentos)."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.strip().lower()


def clean_target(raw: str) -> str:
    raw = raw.split("|", 1)[0]
    raw = raw.split("#", 1)[0]
    raw = raw.strip()
    if raw.endswith(".md"):
        raw = raw[:-3]
    return raw


def parse_frontmatter(text):
    """Devuelve (meta, body) separando el bloque YAML inicial `---`."""
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        return {}, text
    block = m.group(1)
    body = text[m.end():]
    meta = {}
    lines = block.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        km = re.match(r"^([A-Za-z_]+):\s*(.*)$", line)
        if not km:
            i += 1
            continue
        key, val = km.group(1).lower(), km.group(2).strip()
        if key == "tags":
            if val.startswith("["):
                inner = val.strip("[]")
                meta["tags"] = [t.strip().strip("\"'").lstrip("#")
                                for t in inner.split(",") if t.strip()]
            elif val:
                meta["tags"] = [t.strip().strip("\"'").lstrip("#")
                                for t in val.split(",") if t.strip()]
            else:
                arr = []
                j = i + 1
                while j < len(lines) and re.match(r"^\s*-\s+", lines[j]):
                    arr.append(lines[j].split("-", 1)[1].strip().strip("\"'").lstrip("#"))
                    j += 1
                meta["tags"] = arr
                i = j - 1
        elif key == "title":
            meta["title"] = val.strip().strip("\"'")
        i += 1
    return meta, body


def gather():
    notes = []
    for path in sorted(VAULT.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.relative_to(VAULT).parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(VAULT).as_posix()
        meta, body = parse_frontmatter(text)
        title = meta.get("title") or path.stem
        folder = path.parent.relative_to(VAULT).as_posix()
        if folder == ".":
            folder = ""
        notes.append({
            "id": rel,
            "title": title,
            "folder": folder,
            "content": body,
            "fm_tags": meta.get("tags", []),
            "basename": fold(path.stem),
            "basename_rel": fold(rel[:-3]),
        })
    return notes


def build(notes):
    # resolver enlace -> id usando el nombre de archivo (como Obsidian)
    by_name = {}
    for n in notes:
        by_name.setdefault(n["basename"], n["id"])
        by_name.setdefault(n["basename_rel"], n["id"])

    titles = {n["id"]: n["title"] for n in notes}
    folders = sorted({n["folder"] for n in notes})

    links = {}
    ghosts = {}
    tags = {}
    tag_edges = {}

    for n in notes:
        text = n["content"]
        # Quitar bloques de código para no leer enlaces dentro de ellos.
        scrubbed = re.sub(r"```.*?```", "", text, flags=re.S)
        scrubbed = re.sub(r"`[^`]*`", "", scrubbed)

        found = set()
        for m in WIKILINK.finditer(scrubbed):
            t = clean_target(m.group(1))
            if not t:
                continue
            key = fold(t)
            target = by_name.get(key)
            if target is None:
                # puede venir como "Carpeta/Nota"
                target = by_name.get(fold(t.split("/")[-1]))
            if target:
                if target != n["id"]:
                    found.add(target)
            else:
                gid = "ghost:" + key
                ghosts.setdefault(gid, t)
                found.add(gid)
        for m in MDLINK.finditer(scrubbed):
            raw = m.group(1)
            if raw.startswith(("http://", "https://")):
                continue
            key = fold(clean_target(raw.split("/")[-1]))
            target = by_name.get(key)
            if target and target != n["id"]:
                found.add(target)

        for tgt in found:
            k = tuple(sorted((n["id"], tgt)))
            links[k] = links.get(k, 0) + 1

        # etiquetas inline (fuera de encabezados) + frontmatter
        body = HEADING.sub("", scrubbed)
        raw_tags = [m.group(1).strip("/") for m in TAG.finditer(body)]
        raw_tags += [t for t in n.get("fm_tags", []) if t]
        for raw in raw_tags:
            if not raw or len(raw) > 40:
                continue
            tag_id = "tag:" + fold(raw)
            tags.setdefault(tag_id, raw)
            key = tuple(sorted((n["id"], tag_id)))
            tag_edges[key] = tag_edges.get(key, 0) + 1

    degree = {n["id"]: 0 for n in notes}
    for (a, b), w in links.items():
        if a in degree:
            degree[a] += w
        if b in degree:
            degree[b] += w

    nodes = []
    for n in notes:
        tags_of = sorted({tags[t] for (a, t) in tag_edges if a == n["id"]})
        nodes.append({
            "id": n["id"],
            "title": n["title"],
            "folder": n["folder"],
            "content": n["content"],
            "degree": degree[n["id"]],
            "tags": tags_of,
            "type": "note",
        })
    for gid, title in ghosts.items():
        nodes.append({
            "id": gid, "title": title, "folder": "", "content": "",
            "degree": 1, "tags": [], "type": "ghost",
        })
    for tid, title in tags.items():
        nodes.append({
            "id": tid, "title": "#" + title, "folder": "", "content": "",
            "degree": 1, "tags": [], "type": "tag",
        })

    out_links = []
    for (a, b), w in links.items():
        typ = "ghost" if (a.startswith("ghost:") or b.startswith("ghost:")) else "note"
        out_links.append({"s": a, "t": b, "w": w, "type": typ})
    for (a, b), w in tag_edges.items():
        out_links.append({"s": a, "t": b, "w": w, "type": "tag"})

    data = {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "vault": str(VAULT),
        "folders": folders,
        "stats": {
            "notes": len(notes),
            "links": len(links),
            "tags": len(tags),
            "ghosts": len(ghosts),
        },
        "nodes": nodes,
        "links": out_links,
    }
    return data


def main():
    if not VAULT.is_dir():
        sys.exit(f"No existe el vault: {VAULT}")
    data = build(gather())
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("/*__GRAPH_DATA__*/null", payload)
    OUT.write_text(html, encoding="utf-8")
    s = data["stats"]
    print(f"Notas: {s['notes']} · enlaces: {s['links']} · etiquetas: {s['tags']} · rotos: {s['ghosts']}")
    print(f"Escrito: {OUT} ({OUT.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
