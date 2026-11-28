"""Download the 4 dictionary data files for the JP dictionary app (S07; also used by "Update dictionary data").

Inputs:  none (URLs fixed below, see PLAN.md section 4.2).
Outputs: data\\raw\\<file> (4 files) + data\\sources.json (URL, license, size, Content-Length, Last-Modified,
         sha256, date JST).
Usage:   python jpdict_fetch.py  |  python jpdict_fetch.py --check  (HEAD only: files with new data on the server)
"""
import datetime
import email.utils
import hashlib
import json
import pathlib
import sys
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
SOURCES_JSON = HERE / "data" / "sources.json"
JST = datetime.timezone(datetime.timedelta(hours=9))
UA = {"User-Agent": "jpdict-personal/1.0"}
PINNED = {"accents.txt"}        # Kanjium URL = 1 fixed commit: never new data

SOURCES = [
    ("JMdict_e.gz", "https://www.edrdg.org/pub/Nihongo/JMdict_e.gz",
     "EDRDG, CC BY-SA 4.0, https://www.edrdg.org/edrdg/licence.html"),
    ("kanjidic2.xml.gz", "https://www.edrdg.org/kanjidic/kanjidic2.xml.gz",
     "EDRDG, CC BY-SA 4.0, https://www.edrdg.org/edrdg/licence.html"),
    ("accents.txt", "https://raw.githubusercontent.com/mifunetoshiro/kanjium/"
     "685d4d723d6d20bf9beb169103aeac188eb067ad/data/source_files/raw/accents.txt",
     "Kanjium, CC BY-SA 4.0, https://github.com/mifunetoshiro/kanjium/blob/master/LICENSE.txt"),
    ("examples.utf.gz", "https://www.edrdg.org/pub/Nihongo/examples.utf.gz",
     "Tatoeba, CC BY 2.0 FR, https://tatoeba.org/en/terms_of_use"),
]


def fetch_all(progress=print):
    """Download each file one at a time (polite to the EDRDG server). Return list of source records."""
    RAW.mkdir(parents=True, exist_ok=True)
    records = []
    for name, url, lic in SOURCES:
        progress(f"Downloading {name} ...")
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r:
            length = r.headers.get("Content-Length")
            modified = r.headers.get("Last-Modified")
            body = r.read()
        if length and len(body) != int(length):    # cut download: keep all old files
            raise OSError(f"{name}: got {len(body)} bytes, expected {length}")
        (RAW / (name + ".part")).write_bytes(body)
        records.append({
            "file": name, "url": url, "license": lic, "size": len(body),
            "content_length": int(length) if length else None, "last_modified": modified,
            "sha256": hashlib.sha256(body).hexdigest(),
            "date_jst": datetime.datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        })
    for name, _, _ in SOURCES:                    # replace only after all 4 downloads are complete
        (RAW / (name + ".part")).replace(RAW / name)
    SOURCES_JSON.write_text(json.dumps(records, indent=1), encoding="utf-8")
    return records


def check_new(timeout=10):
    """HEAD request per file (no download). Return names of files with new data on the server.
    New = server Last-Modified later than the local file (its recorded Last-Modified, else download time JST).
    Server without Last-Modified: other size = new."""
    try:
        recs = {r["file"]: r for r in json.loads(SOURCES_JSON.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        recs = {}
    new = []
    for name, url, _ in SOURCES:
        if name in PINNED:
            continue
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            length, modified = r.headers.get("Content-Length"), r.headers.get("Last-Modified")
        rec = recs.get(name)
        if not rec:
            new.append(name)
        elif modified:
            if rec.get("last_modified"):
                local = email.utils.parsedate_to_datetime(rec["last_modified"])
            else:
                local = datetime.datetime.strptime(rec["date_jst"], "%Y-%m-%d %H:%M").replace(tzinfo=JST)
            if email.utils.parsedate_to_datetime(modified) > local:
                new.append(name)
        elif length and int(length) != rec.get("size"):
            new.append(name)
    return new


if __name__ == "__main__":
    if "--check" in sys.argv:
        print("new data:", ", ".join(check_new()) or "none")
        sys.exit(0)
    for rec in fetch_all():
        print(rec["file"], rec["size"], rec["content_length"], rec["sha256"][:12])
