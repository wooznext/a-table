"""Génère une adresse par profil : site/<prenom>/index.html + manifest (icône d'écran d'accueil dédiée).

Même app que site/index.html : seul le <head> pointe vers ../icons et vers le manifest du profil.
Le profil est lu dans l'URL par l'app elle-même. Lancé après build.py (CI et en local).
"""
import json, pathlib

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
PROFILES = {"charmaine": "Charmaine", "romain": "Romain", "elen": "Elen", "antoine": "Antoine", "lucas": "Lucas"}

def main():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    page = html.replace('href="icons/', 'href="../icons/')
    assert page != html, "liens icons/ introuvables dans index.html"
    base = json.loads((SITE / "manifest.webmanifest").read_text(encoding="utf-8"))
    for slug, name in PROFILES.items():
        d = SITE / slug
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(page, encoding="utf-8")
        m = dict(base)
        m.update({
            "id": "./", "name": f"À table · {name}", "short_name": "À table",
            "start_url": "./", "scope": "../",  # scope = tout le site : changer de profil reste dans l'app installée
            "icons": [{**i, "src": "../" + i["src"]} for i in base["icons"]],
        })
        (d / "manifest.webmanifest").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"profils : {', '.join(PROFILES)}")

if __name__ == "__main__":
    main()
