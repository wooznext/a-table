#!/usr/bin/env python3
"""Construit site/data/recettes.json depuis la base Notion « Recettes ».

Usage : NOTION_TOKEN=... python3 scripts/build.py
Cache des contenus de page dans .cache/blocks.json (clé = id + last_edited_time),
pour ne re-télécharger que les recettes modifiées.
"""
import json, os, re, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

DS_ID = "2f23472f-0536-81a0-a564-000be296a61c"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "data", "recettes.json")
CACHE = os.path.join(ROOT, ".cache", "blocks.json")
TOKEN = os.environ.get("NOTION_TOKEN")
if not TOKEN:
    sys.exit("NOTION_TOKEN manquant")
H = {"Authorization": "Bearer " + TOKEN, "Notion-Version": "2025-09-03", "Content-Type": "application/json"}


def api(url, body=None, tries=6):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                       headers=H, method="POST" if body is not None else "GET")
            with urllib.request.urlopen(r, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(float(e.headers.get("Retry-After") or 2 ** i))
                continue
            raise
        except urllib.error.URLError:
            if i < tries - 1:
                time.sleep(2 ** i)
                continue
            raise


def prop(p, k):
    v = p["properties"].get(k)
    if not v:
        return None
    ty = v["type"]
    if ty in ("title", "rich_text"):
        return "".join(x["plain_text"] for x in v[ty]).strip()
    if ty == "select":
        return v["select"]["name"] if v["select"] else None
    if ty == "multi_select":
        return [x["name"] for x in v["multi_select"]]
    return v[ty]


# ---------- ingrédients ----------
FRAC = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
NUM = r"(?:\d+(?:[.,]\d+)?(?:/\d+)?|[½¼¾⅓⅔])"
UNITS = (r"kg|g|mg|mL|ml|cl|cL|dl|L|l|c\. à soupe|c\. à café|c\.à\.s|c\.à\.c|cuillères? à soupe|cuillères? à café"
         r"|pincées?|brins?|gousses?|tranches?|bottes?|sachets?|feuilles?|bouquets?|boîtes?|pots?|poignées?|morceaux?|cm")
LINE_RE = re.compile(rf"^(?P<q>{NUM})(?:\s*(?:-|à)\s*(?P<q2>{NUM}))?\s*(?P<x>x\b)?\s*(?:(?P<u>{UNITS})(?![\wÀ-ÿ]))?\s*(?P<n>.*)$")


def num(s):
    if s is None:
        return None
    if s in FRAC:
        return FRAC[s]
    s = s.replace(",", ".")
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b)
    return float(s)


def clean_name(n):
    n = n.strip().strip(",").strip()
    n = re.sub(r"\s+(?:bio|BIO|Bio)(?:\s+FR-BIO-\d+)?(?=\s|$|\()", "", n)
    n = re.sub(r"^(?:de la |de l'|de l’|du |des |de |d'|d’|quelques |un peu de |une |un )", "", n, flags=re.I)
    return n.strip()


def parse_ing(line):
    line = line.strip().strip("•-").strip()
    if not line:
        return None
    m = LINE_RE.match(line)
    if m and m.group("n"):
        q = num(m.group("q"))
        q2 = num(m.group("q2"))
        u = m.group("u") or ""
        u = {"ml": "mL", "cL": "cl", "l": "L"}.get(u, u)
        name = clean_name(m.group("n"))
        note = ""
        pm = re.search(r"\s*\(([^)]*)\)\s*$", name)
        if pm:
            note = pm.group(1)
            name = name[: pm.start()].strip()
        d = {"q": round(q, 3), "u": u, "n": name}
        if q2:
            d["q2"] = round(q2, 3)
        if note:
            d["x"] = note
        return d
    # pas de quantité : « qq brins coriandre », « du sel », « coriandre fraîche »
    raw = line
    qual = ""
    mq = re.match(r"^(qq|quelques|un peu de|1 filet d['’]?|un filet d['’]?)\s*", raw, flags=re.I)
    if mq:
        qual = "quelques" if mq.group(1).lower() == "qq" else mq.group(1).strip()
        raw = raw[mq.end():]
    name = clean_name(raw)
    d = {"n": name}
    if qual:
        d["t"] = qual
    return d


def ingredients(source, text):
    """Renvoie (ingrédients, ustensiles, seq). seq donne l'ordre d'origine :
    ("i", k) ou ("u", k). Les lignes de « Ingrédients EN » suivent cet ordre."""
    ings, ust, seq = [], [], []
    if not text:
        return ings, ust, seq
    lines = [l for l in text.split("\n") if l.strip()]
    if len(lines) == 1 and "," in lines[0] and not re.match(rf"^\s*{NUM}", lines[0]):
        for part in lines[0].split(","):
            if part.strip():
                seq.append(("i", len(ings)))
                ings.append({"n": clean_name(part)})
        return ings, ust, seq
    for l in lines:
        s = l.strip()
        if source == "Quitoque" and not re.match(rf"^({NUM}|qq\b)", s):
            seq.append(("u", len(ust)))
            ust.append(s)
            continue
        d = parse_ing(s)
        if d and d["n"]:
            seq.append(("i", len(ings)))
            ings.append(d)
    return ings, ust, seq


# ---------- contenu de page ----------
def rt(b):
    t = b[b["type"]].get("rich_text", [])
    return "".join(x["plain_text"] for x in t).strip()


def blocks(page_id):
    out, cur = [], None
    while True:
        url = f"https://api.notion.com/v1/blocks/{page_id}/children?page_size=100"
        if cur:
            url += "&start_cursor=" + cur
        d = api(url)
        out += d["results"]
        if not d.get("has_more"):
            return out
        cur = d["next_cursor"]


def parse_body(bl):
    img = None
    sections, tips, intro = [], [], []
    mode = "steps"
    cur = None
    for b in bl:
        ty = b["type"]
        if ty == "image":
            if not img:
                im = b["image"]
                if im["type"] == "external":
                    img = im["external"]["url"]
            continue
        txt = rt(b) if ty in ("heading_1", "heading_2", "heading_3", "paragraph", "numbered_list_item",
                              "bulleted_list_item", "quote", "callout", "to_do") else ""
        if not txt:
            continue
        if ty in ("heading_1", "heading_2"):
            low = txt.lower()
            if "conseil" in low or "astuce" in low:
                mode = "tips"
            elif "préparation" in low or "preparation" in low or "étapes" in low:
                mode = "steps"
            else:
                mode = "steps"
                cur = {"h": txt, "l": []}
                sections.append(cur)
            continue
        if ty == "heading_3":
            if re.match(r"^(dégustez|bon appétit|régalez)", txt, re.I):
                if cur is None:
                    cur = {"h": "", "l": []}
                    sections.append(cur)
                cur["l"].append(txt)
                continue
            cur = {"h": re.sub(r"^\d+\.\s*", "", txt), "l": []}
            sections.append(cur)
            continue
        if mode == "tips":
            tips.append(txt)
            continue
        if not sections and ty == "paragraph":
            intro.append(txt)
            continue
        if cur is None:
            cur = {"h": "", "l": []}
            sections.append(cur)
        cur["l"].append(re.sub(r"^\d+\.\s*", "", txt))
    return img, [s for s in sections if s["l"] or s["h"]], tips, intro


# ---------- traduction anglaise (propriétés Nom EN / Ingrédients EN / Recette EN) ----------
def parse_recette_en(text):
    """« # Intro / # Steps / ## titre / # Tips », une ligne par paragraphe ou étape."""
    intro, st, tips, mode, cur = [], [], [], "steps", None
    for line in (text or "").split("\n"):
        l = line.strip()
        if not l:
            continue
        if l.startswith("## "):
            cur = {"h": l[3:].strip(), "l": []}
            st.append(cur)
            mode = "steps"
            continue
        if l.startswith("# "):
            mode = {"intro": "intro", "tips": "tips"}.get(l[2:].strip().lower(), "steps")
            cur = None
            continue
        if mode == "intro":
            intro.append(l)
        elif mode == "tips":
            tips.append(l)
        else:
            if cur is None:
                cur = {"h": "", "l": []}
                st.append(cur)
            cur["l"].append(l)
    return intro, st, tips


def english(p, ings, ust, seq):
    n = prop(p, "Nom EN")
    if not n:
        return None
    e = {"n": n}
    lines = [l.strip() for l in (prop(p, "Ingrédients EN") or "").split("\n") if l.strip()]
    if lines and len(lines) == len(seq):
        ie, ue = [None] * len(ings), [None] * len(ust)
        for (kind, k), l in zip(seq, lines):
            (ie if kind == "i" else ue)[k] = l
        e["i"], e["u"] = ie, ue
    elif lines:
        print(f"  EN ingrédients désalignés : {n} ({len(lines)} vs {len(seq)})", file=sys.stderr)
    intro, st, tips = parse_recette_en(prop(p, "Recette EN"))
    e.update({"intro": intro, "st": st, "tips": tips})
    return {k: v for k, v in e.items() if v not in (None, [], "")}


def main():
    pages, cur = [], None
    while True:
        b = {"page_size": 100}
        if cur:
            b["start_cursor"] = cur
        d = api(f"https://api.notion.com/v1/data_sources/{DS_ID}/query", b)
        pages += d["results"]
        if not d["has_more"]:
            break
        cur = d["next_cursor"]
    print(f"{len(pages)} recettes", file=sys.stderr)

    cache = {}
    if os.path.exists(CACHE):
        cache = json.load(open(CACHE))
    todo = [p for p in pages if cache.get(p["id"], {}).get("e") != p["last_edited_time"]]
    print(f"{len(todo)} pages à (re)télécharger", file=sys.stderr)

    def fetch(p):
        return p["id"], {"e": p["last_edited_time"], "b": parse_body(blocks(p["id"]))}

    with ThreadPoolExecutor(max_workers=3) as ex:
        for i, (pid, v) in enumerate(ex.map(fetch, todo), 1):
            cache[pid] = v
            if i % 50 == 0:
                print(f"  {i}/{len(todo)}", file=sys.stderr)
                os.makedirs(os.path.dirname(CACHE), exist_ok=True)
                json.dump(cache, open(CACHE, "w"))
    ids = {p["id"] for p in pages}
    cache = {k: v for k, v in cache.items() if k in ids}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w"))

    recs, en = [], {}
    for p in pages:
        src = prop(p, "Source")
        img, sections, tips, intro = cache[p["id"]]["b"]
        if not img and p.get("cover"):
            c = p["cover"]
            img = c.get("external", {}).get("url") if c["type"] == "external" else None
        ings, ust, seq = ingredients(src, prop(p, "Ingrédients détaillés"))
        portions = prop(p, "Portions") or (2 if src == "Quitoque" else 4)
        r = {
            "id": p["id"].replace("-", ""),
            "n": prop(p, "Nom"),
            "s": src,
            "c": prop(p, "Catégorie"),
            "t": prop(p, "Temps total (min)"),
            "tp": prop(p, "Temps préparation (min)"),
            "p": portions,
            "img": img,
            "url": prop(p, "URL"),
            "fav": bool(prop(p, "favori")),
            "fb": prop(p, "Favori de") or [],
            "nb": prop(p, "Écarté par") or [],
            "ns": prop(p, "Nutriscore"),
            "kcal": prop(p, "Calories (kcal)"),
            "th": prop(p, "Équipement") == "Thermomix",
            "al": prop(p, "Allergènes") or [],
            "ing": ings,
            "ust": ust,
            "st": sections,
            "tips": tips,
            "intro": intro,
            "tags": prop(p, "Ingrédients") or [],
            "cr": p["created_time"][:10],
        }
        recs.append({k: v for k, v in r.items() if v not in (None, [], "")})
        tr = english(p, ings, ust, seq)
        if tr:
            en[r["id"]] = tr
    recs.sort(key=lambda r: r["n"].lower())
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = {"built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "recettes": recs}
    json.dump(data, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"OK {len(recs)} recettes -> {OUT} ({os.path.getsize(OUT)//1024} Ko)", file=sys.stderr)
    out_en = OUT.replace(".json", ".en.json")
    json.dump({"built": data["built"], "r": en}, open(out_en, "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"EN {len(en)} traductions -> {out_en} ({os.path.getsize(out_en)//1024} Ko)", file=sys.stderr)


if __name__ == "__main__":
    main()
