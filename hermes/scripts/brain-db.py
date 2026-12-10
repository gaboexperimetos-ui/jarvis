#!/usr/bin/env python3
"""brain-db: base unificada del grafo Obsidian/notas con acceso por agente."""
import argparse
import hashlib
import json
import re
import sqlite3
import time
import unicodedata
from pathlib import Path

HOME = Path.home()
DB_DIR = HOME / ".hermes" / "brain"
DB_PATH = DB_DIR / "brain.sqlite"
SCOPES_PATH = DB_DIR / "scopes.json"
SOURCES = [
    ("vault", HOME / "SegundoCerebro"),
    ("basic", HOME / "basic-memory"),
]

try:
    import yaml
except Exception:
    yaml = None

DEFAULT_SCOPES = {
    "personal": {"areas": ["*"], "tags": [], "paths": ["*"], "read": True, "write": True},
    "colegio": {
        "areas": ["Estudio"],
        "tags": ["estudio", "colegio", "horario", "tareas", "temario",
                 "examen", "clase", "escuela", "10mo"],
        "paths": ["Horario", "Calendario", "Tareas", "temario"],
        "read": True,
        "write": False,
    },
    "economia": {
        "areas": ["Economía"],
        "tags": ["economia", "dinero", "finanzas", "presupuesto", "gasto"],
        "paths": [],
        "read": True,
        "write": True,
    },
    "codigo": {
        "areas": ["Proyectos", "IA local"],
        "tags": ["proyecto", "codigo", "styp", "llm", "ia", "opencode"],
        "paths": ["proyectos", "styp", "basic-memory/opencode",
                  "basic-memory/llm", "basic-memory/cyberhex"],
        "read": True,
        "write": True,
    },
}

WIKI = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MDLINK = re.compile(r"\]\(([^)]+?\.md)(?:#[^)]*)?\)")
HEAD = re.compile(r"^(#{1,6})\s+(.*)$")


def norm(value):
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    text = re.sub(r"[\s_]+", "-", text)
    return re.sub(r"[^a-z0-9\-]", "", text)


def parse_frontmatter(text):
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            meta = {}
            if yaml:
                try:
                    meta = yaml.safe_load(parts[1]) or {}
                except Exception:
                    meta = {}
            if not isinstance(meta, dict):
                meta = {}
            return meta, parts[2]
    return {}, text


def first_h1(body):
    for line in body.splitlines():
        match = HEAD.match(line)
        if match and len(match.group(1)) == 1:
            return match.group(2).strip()
    return ""


def normalize_tags(raw):
    values = []
    if isinstance(raw, str):
        values = re.split(r"[,\s]+", raw)
    elif isinstance(raw, list):
        values = [str(item) for item in raw]
    tags = []
    for value in values:
        value = value.strip().lstrip("#").strip()
        if value and value.lower() not in tags:
            tags.append(value.lower())
    return tags


def detect_area(rel, tags, meta):
    explicit = str(meta.get("area") or "").strip()
    if explicit:
        return explicit
    hay = (rel + " " + " ".join(tags)).lower()
    rules = [
        ("Estudio", ["estudio", "colegio", "horario", "tareas", "temario",
                     "examen", "clase", "escuela", "10mo", "franc"]),
        ("Economía", ["economia", "dinero", "finanzas", "presupuesto", "gasto"]),
        ("IA local", ["ia-local", "llm", "modelo", "bonsai", "llama", "ia "]),
        ("Proyectos", ["proyecto", "styp", "cyberhex", "opencode", "codigo"]),
        ("Personal", ["personal", "diario", "vida"]),
    ]
    for area, keys in rules:
        if any(key in hay for key in keys):
            return area
    return "—"


def chunk_body(body):
    chunks = []
    heading = ""
    buffer = []

    def flush():
        nonlocal buffer
        if buffer:
            paragraph = "\n".join(buffer).strip()
            if paragraph:
                chunks.append((heading, paragraph))
            buffer = []

    for line in body.splitlines():
        match = HEAD.match(line)
        if match:
            flush()
            heading = match.group(2).strip()
            continue
        if not line.strip():
            flush()
            continue
        buffer.append(line)
        if sum(len(item) for item in buffer) > 1200:
            flush()
    flush()
    return chunks


def extract_links(body):
    out = []
    for match in WIKI.finditer(body):
        out.append(match.group(1).strip())
    for match in MDLINK.finditer(body):
        out.append(Path(match.group(1).strip()).stem)
    return out


def connect():
    DB_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db(con):
    con.executescript(
        """
        PRAGMA journal_mode=WAL;
        DROP TABLE IF EXISTS notes;
        DROP TABLE IF EXISTS links;
        DROP TABLE IF EXISTS tags;
        DROP TABLE IF EXISTS chunks_fts;
        DROP TABLE IF EXISTS meta;
        CREATE TABLE notes(
            id INTEGER PRIMARY KEY, source TEXT, path TEXT UNIQUE, rel TEXT,
            title TEXT, stem TEXT, area TEXT, tags TEXT, mtime REAL,
            hash TEXT, words INTEGER);
        CREATE TABLE links(
            id INTEGER PRIMARY KEY, src_id INT, target_raw TEXT,
            target_key TEXT, target_id INT, kind TEXT);
        CREATE TABLE tags(note_id INT, tag TEXT);
        CREATE VIRTUAL TABLE chunks_fts USING fts5(
            body, note_id UNINDEXED, title UNINDEXED, path UNINDEXED,
            area UNINDEXED, heading UNINDEXED, ord UNINDEXED,
            tokenize='unicode61 remove_diacritics 2');
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        """
    )


def build(con):
    init_db(con)
    for source, root in SOURCES:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.md")):
            rel = str(path.relative_to(root))
            if any(part.startswith(".") for part in Path(rel).parts):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            meta, body = parse_frontmatter(text)
            tags = normalize_tags(meta.get("tags"))
            title = str(meta.get("title") or first_h1(body) or path.stem)
            area = detect_area(rel, tags, meta)
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
            con.execute(
                "INSERT OR IGNORE INTO notes(source,path,rel,title,stem,area,"
                "tags,mtime,hash,words) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (source, str(path), rel, title, path.stem, area,
                 json.dumps(tags, ensure_ascii=False), path.stat().st_mtime,
                 digest, len(body.split())),
            )
            note_id = con.execute(
                "SELECT id FROM notes WHERE path=?", (str(path),)
            ).fetchone()[0]
            for tag in tags:
                con.execute("INSERT INTO tags VALUES(?,?)", (note_id, tag))
            for order, (heading, paragraph) in enumerate(chunk_body(body)):
                con.execute(
                    "INSERT INTO chunks_fts(body,note_id,title,path,area,"
                    "heading,ord) VALUES(?,?,?,?,?,?,?)",
                    (paragraph, note_id, title, str(path), area, heading, order),
                )
            for raw in extract_links(body):
                con.execute(
                    "INSERT INTO links(src_id,target_raw,target_key,target_id,"
                    "kind) VALUES(?,?,?,?,?)",
                    (note_id, raw, norm(raw), None, "wikilink"),
                )

    index = {}
    for row in con.execute("SELECT id,title,stem,rel FROM notes").fetchall():
        index.setdefault(norm(row["title"]), row["id"])
        index.setdefault(norm(row["stem"]), row["id"])
        index.setdefault(norm(Path(row["rel"]).stem), row["id"])
    for row in con.execute(
        "SELECT id,target_key FROM links WHERE target_id IS NULL"
    ).fetchall():
        target = index.get(row["target_key"])
        if target:
            con.execute(
                "UPDATE links SET target_id=? WHERE id=?", (target, row["id"])
            )
    con.execute(
        "INSERT OR REPLACE INTO meta VALUES('built_at',?)",
        (time.strftime("%Y-%m-%dT%H:%M:%S"),),
    )
    con.commit()


def load_scopes():
    if not SCOPES_PATH.exists():
        SCOPES_PATH.parent.mkdir(parents=True, exist_ok=True)
        SCOPES_PATH.write_text(
            json.dumps(DEFAULT_SCOPES, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    try:
        return json.loads(SCOPES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_SCOPES)


def allowed_ids(con, agent):
    if not agent or agent in ("all", "*", "personal"):
        return None
    scopes = load_scopes()
    scope = scopes.get(agent)
    if not scope:
        return set()
    tags_wanted = {t.lower() for t in scope.get("tags", [])}
    paths = [p.lower() for p in scope.get("paths", [])]
    areas = scope.get("areas", [])
    allowed = set()
    for row in con.execute(
        "SELECT id,rel,title,area,tags FROM notes"
    ).fetchall():
        tags = set(json.loads(row["tags"] or "[]"))
        hay = (row["rel"] + " " + row["title"]).lower()
        ok = "*" in areas or (row["area"] or "") in areas
        if not ok and tags & tags_wanted:
            ok = True
        if not ok and any(p in hay for p in paths):
            ok = True
        if ok:
            allowed.add(row["id"])
    return allowed


def fts_query(text):
    tokens = [t for t in re.findall(r"\w+", text.lower()) if len(t) > 1]
    if not tokens:
        return None
    return " OR ".join('"%s"' % t for t in tokens)


def search(con, query, agent=None, limit=5):
    match = fts_query(query)
    if not match:
        return []
    allowed = allowed_ids(con, agent)
    if allowed is not None and not allowed:
        return []
    sql = (
        "SELECT note_id,title,path,area,heading,"
        "snippet(chunks_fts,0,'«','»','…',14) AS snip,"
        "bm25(chunks_fts) AS score FROM chunks_fts "
        "WHERE chunks_fts MATCH ?"
    )
    params = [match]
    if allowed is not None:
        sql += " AND note_id IN (%s)" % ",".join("?" * len(allowed))
        params.extend(allowed)
    sql += " ORDER BY score LIMIT ?"
    params.append(max(limit * 4, limit))
    seen = {}
    for row in con.execute(sql, params).fetchall():
        if row["note_id"] not in seen:
            seen[row["note_id"]] = row
        if len(seen) >= limit:
            break
    return list(seen.values())


def find_note(con, reference):
    key = norm(Path(reference).stem if reference.endswith(".md") else reference)
    rows = con.execute("SELECT id,title,path,rel,area,tags FROM notes").fetchall()
    for row in rows:
        if key in (norm(row["title"]), norm(Path(row["rel"]).stem)):
            return row
    for row in rows:
        if key and (key in norm(row["rel"]) or key in norm(row["title"])):
            return row
    return None


def cmd_build(con, args):
    build(con)
    stats = {
        "notes": con.execute("SELECT COUNT(*) FROM notes").fetchone()[0],
        "links": con.execute("SELECT COUNT(*) FROM links").fetchone()[0],
        "resolved": con.execute(
            "SELECT COUNT(*) FROM links WHERE target_id IS NOT NULL"
        ).fetchone()[0],
        "chunks": con.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0],
        "built_at": con.execute(
            "SELECT value FROM meta WHERE key='built_at'"
        ).fetchone()[0],
    }
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def cmd_stats(con, args):
    if not DB_PATH.exists():
        print("no existe la base; ejecute: brain-db.py build")
        return
    for row in con.execute(
        "SELECT source, COUNT(*) n FROM notes GROUP BY source ORDER BY n DESC"
    ):
        print("fuente %-8s %d notas" % (row["source"], row["n"]))
    for row in con.execute(
        "SELECT area, COUNT(*) n FROM notes GROUP BY area ORDER BY n DESC"
    ):
        print("área   %-14s %d notas" % (row["area"], row["n"]))
    total = con.execute("SELECT COUNT(*) FROM links").fetchone()[0]
    resolved = con.execute(
        "SELECT COUNT(*) FROM links WHERE target_id IS NOT NULL"
    ).fetchone()[0]
    chunks = con.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
    print("enlaces %d (%d resueltos) · fragmentos %d" % (total, resolved, chunks))
    print("construido:", con.execute(
        "SELECT value FROM meta WHERE key='built_at'"
    ).fetchone()[0])


def cmd_search(con, args):
    results = search(con, args.query, args.agent, args.k)
    if not results:
        scope = args.agent or "personal"
        print("sin resultados para '%s' (agente: %s)" % (args.query, scope))
        return
    for row in results:
        print("- %s [%s] %s" % (row["title"], row["area"], row["path"]))
        print("  %s" % row["snip"].replace("\n", " "))


def cmd_graph(con, args):
    note = find_note(con, args.note)
    if not note:
        print("no encontré la nota:", args.note)
        return
    print("%s  [%s]  %s" % (note["title"], note["area"], note["path"]))
    outgoing = con.execute(
        "SELECT l.target_raw, n.title FROM links l "
        "LEFT JOIN notes n ON n.id=l.target_id WHERE l.src_id=?",
        (note["id"],),
    ).fetchall()
    backlinks = con.execute(
        "SELECT n.title, n.path FROM links l JOIN notes n ON n.id=l.src_id "
        "WHERE l.target_id=?",
        (note["id"],),
    ).fetchall()
    tags = con.execute(
        "SELECT tag FROM tags WHERE note_id=?", (note["id"],)
    ).fetchall()
    print("tags:", ", ".join(t["tag"] for t in tags) or "—")
    print("salientes (%d):" % len(outgoing))
    for row in outgoing:
        print("  ->", row["title"] or (row["target_raw"] + " (sin resolver)"))
    print("entrantes (%d):" % len(backlinks))
    for row in backlinks:
        print("  <-", row["title"])


def cmd_scopes(con, args):
    for name, scope in load_scopes().items():
        print("%s: áreas=%s · tags=%s · rutas=%s · lectura=%s escritura=%s" % (
            name, scope.get("areas"), scope.get("tags"), scope.get("paths"),
            scope.get("read"), scope.get("write")))


def cmd_check(con, args):
    note = find_note(con, args.note)
    if not note:
        print("no encontré la nota:", args.note)
        return
    allowed = allowed_ids(con, args.agent)
    if allowed is None:
        print("%s -> %s: lectura SÍ (alcance total)" % (args.agent, note["title"]))
        return
    print("%s -> %s: lectura %s" % (
        args.agent, note["title"], "SÍ" if note["id"] in allowed else "NO"))


def main():
    parser = argparse.ArgumentParser(description="Base unificada del grafo de notas")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("stats")
    p.set_defaults(func=cmd_stats)
    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("-k", type=int, default=5)
    p.add_argument("--agent", default=None)
    p.set_defaults(func=cmd_search)
    p = sub.add_parser("graph")
    p.add_argument("note")
    p.set_defaults(func=cmd_graph)
    p = sub.add_parser("scopes")
    p.set_defaults(func=cmd_scopes)
    p = sub.add_parser("check")
    p.add_argument("agent")
    p.add_argument("note")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    con = connect()
    args.func(con, args)


if __name__ == "__main__":
    main()
