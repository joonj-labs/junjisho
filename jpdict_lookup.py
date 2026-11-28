"""Lookup core for the JP dictionary app: sentence -> words with readings, meanings, pitch, POS, kanji (no UI, no LLM).

Inputs:  data\\dict.sqlite (from jpdict_build.py), fugashi + unidic-lite.
Outputs: Dictionary.lookup(text) -> list[Word]; Dictionary.examples(word, n=3) -> list[(ja, en)] (lazy, separate call).
         English text (no Japanese character) -> Japanese words for it (1 Word per JMdict entry, best first).
Usage:   from jpdict_lookup import Dictionary; d = Dictionary(); words = d.lookup("食べさせられた")
"""
import json
import math
import pathlib
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field

import fugashi

from jpdict_build import eng_norm, eng_tokens

HERE = pathlib.Path(__file__).resolve().parent
DB = HERE / "data" / "dict.sqlite"
MAX_CHARS = 2000
MAX_COMPOUND = 6
MAX_EN_WORDS = 12        # English search: Japanese words shown
JP_CHAR = re.compile(r"[぀-ヿ一-鿿㐀-䶿々]")

# token kinds that can be part of a noun compound (longest JMdict match)
COMPOUND_POS = {"名詞", "接頭辞", "接尾辞"}
CONTENT_POS = {"名詞", "動詞", "形容詞", "形状詞", "副詞", "連体詞", "接続詞", "感動詞", "代名詞", "接頭辞", "接尾辞"}
# auxiliary verbs after て / で that stay in the verb chain
TE_AUX = {"いる", "居る", "しまう", "仕舞う", "おく", "置く", "みる", "見る", "くる", "来る", "いく", "行く",
          "ある", "有る", "あげる", "上げる", "くれる", "呉れる", "もらう", "貰う", "ください", "下さる"}
AUX_LABEL = {
    "させる": "causative", "せる": "causative", "られる": "passive / potential", "れる": "passive / potential",
    "た": "past", "だ": "copula", "ます": "polite", "ない": "negative", "ぬ": "negative", "ん": "negative",
    "たい": "want to", "う": "volitional", "よう": "volitional", "そう": "looks like / hearsay",
    "らしい": "seems", "まい": "negative volitional", "です": "polite copula", "て": "te-form", "で": "te-form",
    "ば": "conditional", "いる": "ongoing / state", "居る": "ongoing / state", "しまう": "completed / regret",
    "仕舞う": "completed / regret", "おく": "in advance", "置く": "in advance", "みる": "try", "見る": "try",
    "くる": "come to", "来る": "come to", "いく": "go on", "行く": "go on", "ある": "resulting state",
    "有る": "resulting state", "あげる": "do for someone", "くれる": "do for me", "もらう": "have done",
    "する": "suru-verb", "為る": "suru-verb",
}
SMALL_KANA = set("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")


def kata_to_hira(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s or "")


def is_kanji(c):
    return "一" <= c <= "鿿" or "㐀" <= c <= "䶿" or c == "々"


def has_kanji(s):
    return any(is_kanji(c) for c in s)


def is_kana(s):
    return all("぀" <= c <= "ヿ" for c in s)


def morae(reading):
    """Split kana into morae (small ya/yu/yo join the previous mora)."""
    out = []
    for c in reading:
        if c in SMALL_KANA and out:
            out[-1] += c
        else:
            out.append(c)
    return out


def pitch_pattern(reading, n):
    """Return list of (mora, high) for accent number n (0 = heiban). Drop is after mora n."""
    m = morae(reading)
    if n == 0:
        return [(x, i > 0) for i, x in enumerate(m)]
    if n == 1:
        return [(x, i == 0) for i, x in enumerate(m)]
    return [(x, 0 < i < n) for i, x in enumerate(m)]


@dataclass
class Word:
    surface: str
    base: str                      # dictionary form
    reading: str                   # hiragana reading of surface
    base_reading: str              # hiragana reading of dictionary form
    pos_ja: str
    content: bool
    chain: list = field(default_factory=list)      # [(surface, label)] after the head
    entries: list = field(default_factory=list)    # JMdict entries (dict), best first
    pitch: list = field(default_factory=list)      # [(reading, [n, ...], source)]
    segments: list = field(default_factory=list)   # no exact match: [(text, entries)]
    kanji: list = field(default_factory=list)      # [(char, data dict)]
    start: int = 0
    end: int = 0


class Dictionary:
    def __init__(self, db_path=DB):
        self.con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
        self.tagger = fugashi.Tagger()
        self.labels = dict(self.con.execute("SELECT code, label FROM pos_label"))
        self.has_english = self.con.execute("SELECT 1 FROM sqlite_master WHERE name='eng_full'").fetchone() is not None
        self._entry_cache = {}

    def close(self):
        self.con.close()

    # ---------- db helpers ----------
    def entry(self, seq):
        e = self._entry_cache.get(seq)
        if e is None:
            rank, data = self.con.execute("SELECT rank, data FROM entry WHERE seq=?", (seq,)).fetchone()
            e = json.loads(data)
            e["seq"], e["rank"] = seq, rank
            self._entry_cache[seq] = e
        return e

    def find(self, text, reading=None, prefer_pos=None):
        """Entries whose kanji form (or kana form) = text. Best first."""
        if not text:
            return []
        rows = self.con.execute("SELECT seq, rank FROM kform WHERE text=?", (text,)).fetchall()
        if not rows or is_kana(text):
            rows += self.con.execute("SELECT seq, rank FROM rform WHERE text=?", (text,)).fetchall()
        best = {}
        for seq, rank in rows:
            best[seq] = min(rank, best.get(seq, 99))
        scored = []
        for seq, rank in best.items():
            e = self.entry(seq)
            score = rank
            if reading and not any(r["t"] == reading for r in e["r"]):
                score += 20
            if prefer_pos and not any(p in prefer_pos for s in e["s"] for p in s["pos"]):
                score += 10
            if is_kana(text) and e["k"] and not any(r["t"] == text and r["nokanji"] for r in e["r"]):
                # kana lookup: prefer entries usually written in kana
                uk = any("uk" in s["misc"] for s in e["s"])
                score += 0 if uk else 3
            scored.append((score, seq))
        scored.sort()
        return [self.entry(seq) for _, seq in scored[:6]]

    def is_word(self, text):
        return self.con.execute("SELECT 1 FROM kform WHERE text=? LIMIT 1", (text,)).fetchone() is not None

    def pitch_for(self, base, reading):
        rows = self.con.execute("SELECT reading, accent FROM pitch WHERE word=?", (base,)).fetchall()
        if reading:
            rows = [r for r in rows if r[0] == reading]
        out = []
        for rd, acc in rows:
            nums = [int(x) for x in acc.replace("(", ",").replace(")", "").split(",") if x.strip().isdigit()]
            if nums:
                out.append((rd, nums, "Kanjium"))
        return out

    def kanji_info(self, ch):
        row = self.con.execute("SELECT data FROM kanji WHERE literal=?", (ch,)).fetchone()
        return json.loads(row[0]) if row else None

    def pos_label(self, code):
        return self.labels.get(code, code)

    def examples(self, word, n=3):
        """Up to n example sentences (Japanese, English) for a Word. Separate call (lazy)."""
        heads = []
        if word.entries:
            e = word.entries[0]
            heads = [k["t"] for k in e["k"][:2]] + [r["t"] for r in e["r"][:1]]
        heads = heads or [word.base]
        out = []
        for h in heads:
            rows = self.con.execute(
                "SELECT s.ja, s.en FROM ex_link l JOIN sentence s ON s.id=l.sid "
                "WHERE l.head=? ORDER BY l.checked DESC, length(s.ja) LIMIT ?", (h, n - len(out))).fetchall()
            out += [r for r in rows if r not in out]
            if len(out) >= n:
                break
        return out

    # ---------- parsing ----------
    def _tokens(self, text):
        toks = []
        pos = 0
        for w in self.tagger(text):
            f = w.feature
            start = text.find(w.surface, pos)
            start = pos if start < 0 else start
            pos = start + len(w.surface)
            lemma = (f.lemma or w.surface).split("-")[0]
            base = f.orthBase if f.orthBase and f.orthBase != "*" else w.surface
            toks.append({
                "s": w.surface, "pos1": f.pos1, "pos2": f.pos2, "base": base, "lemma": lemma,
                "kana": kata_to_hira(f.kana) if f.kana and f.kana != "*" else kata_to_hira(w.surface),
                "kanaBase": kata_to_hira(f.kanaBase) if f.kanaBase and f.kanaBase != "*" else "",
                "aType": f.aType if f.aType and f.aType != "*" else "", "start": start, "end": pos,
            })
        return toks

    def _group(self, toks):
        """Group tokens into display words: noun compounds (longest JMdict match), verb / adjective chains."""
        groups = []
        i, n = 0, len(toks)
        while i < n:
            t = toks[i]
            # noun compound: longest span that is a JMdict kanji form
            if t["pos1"] in COMPOUND_POS and t["pos1"] != "接尾辞" or (t["pos1"] == "接尾辞" and not groups):
                for j in range(min(n, i + MAX_COMPOUND), i + 1, -1):
                    span = toks[i:j]
                    if all(x["pos1"] in COMPOUND_POS for x in span):
                        text = "".join(x["s"] for x in span)
                        if has_kanji(text) and self.is_word(text):
                            groups.append({"head": span, "chain": [], "kind": "compound"})
                            i = j
                            break
                else:
                    groups.append({"head": [t], "chain": [], "kind": "single"})
                    i += 1
                # noun + する -> suru verb chain; 〜的 + な / に -> na-adjective chain
                g = groups[-1]
                if i < n and toks[i]["lemma"] in ("為る",) and toks[i]["pos1"] == "動詞":
                    g["chain"].append(toks[i])
                    g["kind"] = "suru"
                    i = self._extend_chain(toks, i + 1, g)
                elif g["head"][-1]["pos2"] == "形状詞的":
                    i = self._extend_chain(toks, i, g)
                continue
            if t["pos1"] in ("動詞", "形容詞") or (t["pos1"] == "形状詞" and t["pos2"] != "助動詞語幹"):
                g = {"head": [t], "chain": [], "kind": "inflect"}
                groups.append(g)
                i = self._extend_chain(toks, i + 1, g)
                continue
            g = {"head": [t], "chain": [], "kind": "single"}
            groups.append(g)
            i += 1
            if t["pos1"] == "接尾辞" and t["pos2"] == "形状詞的":
                i = self._extend_chain(toks, i, g)
        return groups

    def _extend_chain(self, toks, i, g):
        n = len(toks)
        while i < n:
            t = toks[i]
            if t["pos1"] == "助動詞" or (t["pos1"] == "形状詞" and t["pos2"] == "助動詞語幹"):
                g["chain"].append(t)
                i += 1
            elif (t["pos1"] == "助詞" and t["pos2"] == "接続助詞" and t["base"] in ("て", "で", "ば")):
                nxt = toks[i + 1] if i + 1 < n else None
                if t["base"] == "ば":
                    g["chain"].append(t)
                    i += 1
                    break
                if nxt and nxt["pos1"] == "動詞" and (nxt["base"] in TE_AUX or nxt["lemma"] in TE_AUX):
                    g["chain"] += [t, nxt]
                    i += 2
                else:
                    g["chain"].append(t)
                    i += 1
                    break
            elif t["pos1"] == "接尾辞" and t["pos2"] in ("動詞的", "形容詞的"):
                g["chain"].append(t)
                i += 1
            else:
                break
        return i

    def _label(self, t, prev):
        b = t["base"]
        if t["pos1"] == "形状詞" and t["pos2"] == "助動詞語幹":
            return AUX_LABEL.get(b.split("-")[0], "auxiliary")
        if b == "た" and t["s"].startswith("たら"):
            return "conditional"
        if b == "だ" and prev and (prev["pos1"] == "形状詞" or prev["pos2"] == "形状詞的"):
            return {"な": "attributive (na)", "に": "adverbial (ni)"}.get(t["s"], "copula")
        if b in ("られる", "れる") and prev and prev["base"] in ("させる", "せる"):
            return "passive"
        return AUX_LABEL.get(b, AUX_LABEL.get(t["lemma"], "auxiliary"))

    # ---------- main ----------
    def is_english(self, text):
        """No Japanese character and at least 1 Latin letter -> English search."""
        text = unicodedata.normalize("NFKC", text or "")
        return not JP_CHAR.search(text) and re.search(r"[A-Za-z]", text) is not None

    def _english_hits(self, key):
        """{seq: base score} for 1 English key. Lower = better: exact gloss before word-in-gloss; early sense and
        first gloss in the sense better; JMdict priority rank (1 common ... 9 no tag)."""
        hits = {}
        for seq, sense, gpos in self.con.execute("SELECT seq, sense, gpos FROM eng_full WHERE key=?", (key,)):
            hits[seq] = min(hits.get(seq, 99), 3 * sense + gpos)
        toks = eng_tokens(key)
        if len(hits) < MAX_EN_WORDS and toks:
            per_tok = []
            for t in toks:
                rows = self.con.execute("SELECT seq, sense, gpos, glen FROM eng_tok WHERE tok=?", (t,)).fetchall()
                per_tok.append({seq: (sense, gpos, glen) for seq, sense, gpos, glen in rows})
            for seq in set.intersection(*(set(p) for p in per_tok)):
                if seq not in hits:
                    sense, gpos, glen = per_tok[0][seq]
                    hits[seq] = 20 + 3 * sense + gpos + glen
        rank = dict(self.con.execute(f"SELECT seq, rank FROM entry WHERE seq IN ({','.join('?' * len(hits))})",
                                     list(hits))) if hits else {}
        return {seq: s + rank.get(seq, 9) for seq, s in hits.items()}

    def _corpus_bonus(self, e):
        """Common word bonus: example sentences in the Tanaka corpus for the main form (0 ... about 2)."""
        head = e["k"][0]["t"] if e["k"] else e["r"][0]["t"]
        n = self.con.execute("SELECT count(*) FROM ex_link WHERE head=?", (head,)).fetchone()[0]
        return 0.6 * math.log10(1 + n)

    def lookup_english(self, text):
        """English word / short phrase -> Japanese words (1 Word per JMdict entry, best first)."""
        key = eng_norm(text)
        keys = [key]
        if key.endswith("ies"):                              # simple plural: cities -> city
            keys.append(key[:-3] + "y")
        elif key.endswith("es"):
            keys += [key[:-2], key[:-1]]
        elif key.endswith("s") and not key.endswith("ss"):
            keys.append(key[:-1])
        hits = {}
        try:
            for k in keys:
                for seq, s in self._english_hits(k).items():
                    hits[seq] = min(s, hits.get(seq, 99))
        except sqlite3.OperationalError:                     # old database without English index
            return []
        top = sorted(hits, key=lambda s: (hits[s], s))[:40]          # corpus count only for the best 40
        score = {seq: hits[seq] - self._corpus_bonus(self.entry(seq)) for seq in top}
        words = []
        for seq in sorted(top, key=lambda s: (score[s], s))[:MAX_EN_WORDS]:
            e = self.entry(seq)
            uk = bool(e["s"]) and "uk" in e["s"][0]["misc"]
            rd = e["r"][0]["t"] if e["r"] else ""
            surface = e["k"][0]["t"] if e["k"] and not uk else rd
            w = Word(surface=surface, base=surface, reading=kata_to_hira(rd), base_reading=kata_to_hira(rd),
                     pos_ja="", content=True, entries=[e])
            w.pitch = self.pitch_for(surface, kata_to_hira(rd))
            w.kanji = [(c, d) for c in dict.fromkeys(surface) if is_kanji(c) and (d := self.kanji_info(c))]
            words.append(w)
        return words

    def lookup(self, text):
        text = unicodedata.normalize("NFKC", text or "").strip()[:MAX_CHARS]
        if not text:
            return []
        if self.is_english(text):
            return self.lookup_english(text)
        toks = self._tokens(text)
        words = []
        for g in self._group(toks):
            head = g["head"]
            surface = "".join(t["s"] for t in head + g["chain"])
            h0 = head[0]
            if g["kind"] == "compound":
                base = "".join(t["s"] for t in head)
                base_reading = "".join(t["kana"] for t in head)
            else:
                base = h0["base"]
                base_reading = h0["kanaBase"] or h0["kana"]
            w = Word(surface=surface, base=base, reading="".join(t["kana"] for t in head + g["chain"]),
                     base_reading=base_reading, pos_ja=h0["pos1"], content=h0["pos1"] in CONTENT_POS,
                     start=head[0]["start"], end=(head + g["chain"])[-1]["end"])
            prev = head[-1]
            for t in g["chain"]:
                w.chain.append((t["s"], self._label(t, prev)))
                prev = t
            if h0["pos1"] in ("補助記号", "記号", "空白"):
                words.append(w)
                continue
            prefer = ("prt",) if h0["pos1"] == "助詞" else ("aux", "aux-v", "cop") if h0["pos1"] == "助動詞" else None
            keys = [base, h0["base"], h0["lemma"], h0["s"]] if g["kind"] != "compound" else [base]
            if is_kana(base) and has_kanji(h0["lemma"]) and h0["pos1"] not in ("助詞", "助動詞"):
                keys.insert(0, h0["lemma"])  # e.g. ほう -> 方, not 報
            for k in dict.fromkeys(keys):
                w.entries = self.find(k, base_reading, prefer)
                if w.entries:
                    break
            if not w.entries and base_reading and g["kind"] != "compound":
                w.entries = self.find(base_reading, base_reading, prefer)
            if not w.entries and has_kanji(base):
                w.segments = self._segments(base)
            w.pitch = self.pitch_for(base, base_reading)
            if not w.pitch and g["kind"] != "compound" and h0["aType"]:
                nums = [int(x) for x in h0["aType"].split(",") if x.isdigit()]
                if nums:
                    w.pitch = [(base_reading, nums, "UniDic")]
            seen = []
            for c in base + surface:
                if is_kanji(c) and c not in seen:
                    seen.append(c)
            w.kanji = [(c, d) for c in seen if (d := self.kanji_info(c))]
            words.append(w)
        return words

    def _segments(self, text):
        """Takoboto-style split: greedy longest JMdict kanji form from the left; leftover = single chars."""
        out, i = [], 0
        while i < len(text):
            for j in range(len(text), i + 1, -1):
                if self.is_word(text[i:j]):
                    out.append((text[i:j], self.find(text[i:j])))
                    i = j
                    break
            else:
                out.append((text[i], self.find(text[i]) if is_kanji(text[i]) else []))
                i += 1
        return out


if __name__ == "__main__":
    import sys
    import time
    d = Dictionary()
    s = sys.argv[1] if len(sys.argv) > 1 else "子供の頃、毎朝母に野菜を食べさせられた。"
    t0 = time.perf_counter()
    ws = d.lookup(s)
    print(f"{(time.perf_counter() - t0) * 1000:.1f} ms")
    for w in ws:
        gl = w.entries[0]["s"][0]["gloss"][:3] if w.entries else [x[0] for x in w.segments]
        print(w.surface, w.base, w.base_reading, w.pos_ja, w.chain, w.pitch[:1], gl)
