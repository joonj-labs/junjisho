# Third-party notices

## In this repository

### Feather icons (MIT)

The UI icons in `assets/ui/` (gear, back, home, search) are rendered from Feather icons
(https://github.com/feathericons/feather).

```
The MIT License (MIT)

Copyright (c) 2013-2023 Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Downloaded at setup (not in this repository)

`jpdict_fetch.py` downloads these files to `data/raw/`. The app shows the credits in Settings > About junjisho.

| Data | Source | License |
|---|---|---|
| JMdict (English), KANJIDIC2 | Electronic Dictionary Research and Development Group (EDRDG), https://www.edrdg.org | CC BY-SA 4.0, https://www.edrdg.org/edrdg/licence.html |
| Pitch accent (`accents.txt`) | Kanjium, https://github.com/mifunetoshiro/kanjium (pinned commit) | CC BY-SA 4.0 |
| Example sentences | Tatoeba (via the EDRDG Tanaka Corpus file), https://tatoeba.org | CC BY 2.0 FR |

The database that `jpdict_build.py` makes from these files (`data/dict.sqlite`) is a derived work of CC BY-SA data.
If you share the database, share it under CC BY-SA 4.0 with the credits above.

## Installed with pip (not in this repository)

| Package | License |
|---|---|
| fugashi (MeCab wrapper, includes MeCab) | MIT AND BSD-3-Clause |
| unidic-lite (UniDic 2.1.2) | MIT (package); BSD (UniDic dictionary) |
