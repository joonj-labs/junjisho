"""Build data\\dict.sqlite from the 4 raw data files (S10; also run by "Update dictionary data").

Inputs:  data\\raw\\JMdict_e.gz, kanjidic2.xml.gz, accents.txt, examples.utf.gz (from jpdict_fetch.py).
Outputs: data\\dict.sqlite (tables entry, kform, rform, eng_full, eng_tok, pos_label, pitch, kanji, sentence,
         ex_link, meta). eng_* = English gloss -> JMdict entry index (English search).
Usage:   python jpdict_build.py
"""
import gzip
import json
import pathlib
import re
import sqlite3
import time
import unicodedata
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
DB = HERE / "data" / "dict.sqlite"

# JMdict priority tags that mark common words (lower rank = more common)
PRI_RANK = {"ichi1": 1, "news1": 1, "spec1": 1, "gai1": 1, "ichi2": 2, "news2": 2, "spec2": 2, "gai2": 2}


def norm(s):
    return unicodedata.normalize("NFKC", s)


def kata_to_hira(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


EN_PAREN = re.compile(r"\([^)]*\)")
EN_NONWORD = re.compile(r"[^a-z0-9'\- ]+")
EN_STOP = {"a", "an", "the", "to", "of", "be", "one's", "oneself", "something", "someone", "somebody", "etc",
           "and", "or", "in", "on", "for", "with", "at", "by", "as", "from", "is"}
EN_MAX_TOKENS = 8       # longer glosses are explanations, not translations: not in the word index


def eng_norm(s):
    """English gloss or query -> key: lower case, no (notes), no leading 'to ', only letters / digits / ' / -."""
    s = EN_NONWORD.sub(" ", EN_PAREN.sub(" ", s.lower()))
    s = " ".join(s.split())
    return s[3:] if s.startswith("to ") else s


def eng_tokens(key):
    return [t for t in key.split() if t not in EN_STOP]


def pri_rank(tags):
    ranks = [PRI_RANK[t] for t in tags if t in PRI_RANK]
    nf = [int(t[2:]) for t in tags if t.startswith("nf")]
    if nf:
        ranks.append(1 + min(nf) / 50.0)
    return min(ranks) if ranks else 9


def build_jmdict(con):
    text = gzip.open(RAW / "JMdict_e.gz", "rt", encoding="utf-8").read()
    # entity code -> English label, from the internal DTD
    labels = dict(re.findall(r'<!ENTITY ([\w-]+) "([^"]*)">', text))
    con.executemany("INSERT INTO pos_label VALUES (?,?)", labels.items())
    # keep entities as short codes instead of letting expat expand them
    body_start = text.index("<JMdict>")
    body = re.sub(r"&([\w-]+);", r"\1", text[body_start:])
    n = 0
    for _, el in ET.iterparse(__import__("io").StringIO(body), events=("end",)):
        if el.tag != "entry":
            continue
        seq = int(el.findtext("ent_seq"))
        kanji = []
        for k in el.findall("k_ele"):
            kanji.append({"t": k.findtext("keb"), "pri": [p.text for p in k.findall("ke_pri")],
                          "inf": [i.text for i in k.findall("ke_inf")]})
        readings = []
        for r in el.findall("r_ele"):
            readings.append({"t": r.findtext("reb"), "pri": [p.text for p in r.findall("re_pri")],
                             "nokanji": r.find("re_nokanji") is not None,
                             "restr": [x.text for x in r.findall("re_restr")]})
        senses = []
        last_pos = []
        for s in el.findall("sense"):
            pos = [p.text for p in s.findall("pos")] or last_pos
            last_pos = pos
            senses.append({"pos": pos, "gloss": [g.text for g in s.findall("gloss") if g.text],
                           "misc": [m.text for m in s.findall("misc")],
                           "field": [f.text for f in s.findall("field")],
                           "info": [i.text for i in s.findall("s_inf")]})
        rank = min([pri_rank(k["pri"]) for k in kanji] + [pri_rank(r["pri"]) for r in readings])
        data = json.dumps({"k": kanji, "r": readings, "s": senses}, ensure_ascii=False)
        con.execute("INSERT INTO entry VALUES (?,?,?)", (seq, rank, data))
        for k in kanji:
            con.execute("INSERT INTO kform VALUES (?,?,?)", (norm(k["t"]), seq, pri_rank(k["pri"])))
        for r in readings:
            con.execute("INSERT INTO rform VALUES (?,?,?)", (norm(r["t"]), seq, pri_rank(r["pri"])))
        full, toks = set(), set()                   # English -> Japanese: best (first) sense per key and entry
        for si, s in enumerate(senses):
            for gi, g in enumerate(s["gloss"]):
                key = eng_norm(g)
                words = key.split()
                if not key or len(words) > EN_MAX_TOKENS:
                    continue
                if key not in full:
                    full.add(key)
                    con.execute("INSERT INTO eng_full VALUES (?,?,?,?)", (key, seq, si, gi))
                for t in eng_tokens(key):
                    if t not in toks:
                        toks.add(t)
                        con.execute("INSERT INTO eng_tok VALUES (?,?,?,?,?)", (t, seq, si, gi, len(words)))
        n += 1
        el.clear()
    return n


def build_kanjidic(con):
    n = 0
    with gzip.open(RAW / "kanjidic2.xml.gz", "rb") as f:
        for _, el in ET.iterparse(f, events=("end",)):
            if el.tag != "character":
                continue
            lit = el.findtext("literal")
            rm = el.find("reading_meaning")
            on, kun, mean, nanori = [], [], [], []
            if rm is not None:
                for g in rm.findall("rmgroup"):
                    on += [r.text for r in g.findall("reading") if r.get("r_type") == "ja_on"]
                    kun += [r.text for r in g.findall("reading") if r.get("r_type") == "ja_kun"]
                    mean += [m.text for m in g.findall("meaning") if m.get("m_lang") is None]
                nanori = [x.text for x in rm.findall("nanori")]
            misc = el.find("misc")
            data = {"on": on, "kun": kun, "mean": mean, "nanori": nanori,
                    "grade": misc.findtext("grade"), "strokes": misc.findtext("stroke_count"),
                    "jlpt": misc.findtext("jlpt"), "freq": misc.findtext("freq")}
            con.execute("INSERT INTO kanji VALUES (?,?)", (lit, json.dumps(data, ensure_ascii=False)))
            n += 1
            el.clear()
    return n


def build_pitch(con):
    loaded = rejected = 0
    rej = []
    for line in (RAW / "accents.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[2]:
            rejected += 1
            rej.append(line)
            continue
        word, reading, acc = parts
        word = norm(word)
        reading = kata_to_hira(norm(reading)) if reading else kata_to_hira(word)
        con.execute("INSERT INTO pitch VALUES (?,?,?)", (word, reading, norm(acc)))
        loaded += 1
    (HERE / "data" / "pitch_rejected.txt").write_text("\n".join(rej), encoding="utf-8")
    return loaded, rejected


B_TOKEN = re.compile(r"^([^(\[{~]+)(?:\(([^)]*)\))?(?:\[(\d+)\])?(?:\{([^}]*)\})?(~)?$")


def build_examples(con):
    n_sent = n_link = 0
    sid = None
    with gzip.open(RAW / "examples.utf.gz", "rt", encoding="utf-8") as f:
        for line in f:
            if line.startswith("A: "):
                ja, _, rest = line[3:].rstrip("\n").partition("\t")
                en = rest.split("#ID=")[0]
                n_sent += 1
                sid = n_sent
                con.execute("INSERT INTO sentence VALUES (?,?,?)", (sid, ja, en))
            elif line.startswith("B: ") and sid is not None:
                seen = set()
                for tok in line[3:].split():
                    m = B_TOKEN.match(tok)
                    if not m:
                        continue
                    head, reading, _, _, checked = m.groups()
                    head = norm(head.split("|")[0])
                    key = (head, reading)
                    if key in seen:
                        continue
                    seen.add(key)
                    con.execute("INSERT INTO ex_link VALUES (?,?,?,?)",
                                (head, kata_to_hira(reading) if reading else None, sid, 1 if checked else 0))
                    n_link += 1
    return n_sent, n_link


def build(progress=print, out=DB):
    t0 = time.perf_counter()
    tmp = out.with_suffix(".sqlite.part")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE entry(seq INTEGER PRIMARY KEY, rank REAL, data TEXT);
        CREATE TABLE kform(text TEXT, seq INTEGER, rank REAL);
        CREATE TABLE rform(text TEXT, seq INTEGER, rank REAL);
        CREATE TABLE eng_full(key TEXT, seq INTEGER, sense INTEGER, gpos INTEGER);
        CREATE TABLE eng_tok(tok TEXT, seq INTEGER, sense INTEGER, gpos INTEGER, glen INTEGER);
        CREATE TABLE pos_label(code TEXT PRIMARY KEY, label TEXT);
        CREATE TABLE pitch(word TEXT, reading TEXT, accent TEXT);
        CREATE TABLE kanji(literal TEXT PRIMARY KEY, data TEXT);
        CREATE TABLE sentence(id INTEGER PRIMARY KEY, ja TEXT, en TEXT);
        CREATE TABLE ex_link(head TEXT, reading TEXT, sid INTEGER, checked INTEGER);
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    """)
    progress("Building JMdict ...")
    counts = {"entry": build_jmdict(con)}
    progress("Building KANJIDIC2 ...")
    counts["kanji"] = build_kanjidic(con)
    progress("Building pitch accent ...")
    counts["pitch_loaded"], counts["pitch_rejected"] = build_pitch(con)
    progress("Building example sentences ...")
    counts["sentence"], counts["ex_link"] = build_examples(con)
    progress("Building indexes ...")
    con.executescript("""
        CREATE INDEX i_kform ON kform(text);
        CREATE INDEX i_rform ON rform(text);
        CREATE INDEX i_eng_full ON eng_full(key);
        CREATE INDEX i_eng_tok ON eng_tok(tok);
        CREATE INDEX i_pitch ON pitch(word, reading);
        CREATE INDEX i_ex ON ex_link(head, checked);
    """)
    src = (HERE / "data" / "sources.json")
    con.execute("INSERT INTO meta VALUES ('sources', ?)", (src.read_text(encoding="utf-8") if src.exists() else "[]",))
    con.execute("INSERT INTO meta VALUES ('counts', ?)", (json.dumps(counts),))
    con.execute("INSERT INTO meta VALUES ('built', ?)", (time.strftime("%Y-%m-%d %H:%M"),))
    con.commit()
    con.execute("ANALYZE")
    con.commit()
    con.close()
    tmp.replace(out)
    counts["seconds"] = round(time.perf_counter() - t0, 1)
    counts["db_mb"] = round(out.stat().st_size / 1e6, 1)
    return counts


if __name__ == "__main__":
    print(build())
