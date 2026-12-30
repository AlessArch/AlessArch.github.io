#!/usr/bin/env python3
"""
build.py — Propage partials/header.html et partials/footer.html
dans toutes les pages HTML du site SWATT, injecte/maintient le
script anti-flash du mode sombre et le preload des polices dans
le <head>, ajoute la mesure d'audience Umami, versionne les assets CSS/JS
pour le cache navigateur, et
met à jour les <lastmod> du sitemap quand le contenu d'une page change.

Usage :
    python3 build.py

À lancer après TOUTE modification du site (contenu d'une page compris,
pour que le sitemap reste à jour), AVANT de commit/push. Les fichiers HTML à la racine sont mis à jour sur place.
"""

import re
import glob
import os
import hashlib

RACINE = os.path.dirname(os.path.abspath(__file__))
PARTIALS = os.path.join(RACINE, "partials")

with open(os.path.join(PARTIALS, "header.html"), encoding="utf-8") as f:
    HEADER_SRC = f.read().rstrip("\n")

with open(os.path.join(PARTIALS, "footer.html"), encoding="utf-8") as f:
    FOOTER_SRC = f.read().rstrip("\n")

# --- Script anti-flash (FOUC) du mode sombre ---
# Doit être inline et exécuté avant le premier rendu, donc injecté directement
# dans le <head> de chaque page (build.py ne peut pas le charger depuis un
# fichier externe comme header/footer, sinon on recrée le flash qu'on évite).
# Lit la préférence manuelle enregistrée (localStorage) et l'applique tout de
# suite ; si rien n'est enregistré, le CSS prend le relais via
# prefers-color-scheme (voir main.css, section 36).
MARQUEUR_DEBUT_THEME = "<!-- SWATT: anti-flash mode sombre -->"
MARQUEUR_FIN_THEME = "<!-- /SWATT: anti-flash mode sombre -->"

SCRIPT_THEME = f"""{MARQUEUR_DEBUT_THEME}
    <script>
    (function () {{
        var theme = localStorage.getItem('swatt-theme');
        if (theme === 'dark' || theme === 'light') {{
            document.documentElement.setAttribute('data-theme', theme);
        }}
    }})();
    </script>
    {MARQUEUR_FIN_THEME}"""

# --- Preload des polices ---
# Les @font-face sont déclarées dans main.css : sans preload, le navigateur
# ne découvre les woff2 qu'après avoir téléchargé ET parsé la feuille de
# style (3 requêtes en série). Le preload lance le téléchargement en
# parallèle du CSS.
# ATTENTION : l'attribut crossorigin est obligatoire même en same-origin.
# Les polices sont toujours récupérées en mode CORS anonyme ; sans lui, le
# navigateur télécharge le fichier deux fois.
MARQUEUR_DEBUT_PRELOAD = "<!-- SWATT: preload polices -->"
MARQUEUR_FIN_PRELOAD = "<!-- /SWATT: preload polices -->"

PRELOAD_POLICES = f"""{MARQUEUR_DEBUT_PRELOAD}
    <link rel="preload" href="/assets/fonts/inter-v20-latin-regular.woff2" as="font" type="font/woff2" crossorigin>
    <link rel="preload" href="/assets/fonts/inter-v20-latin-700.woff2" as="font" type="font/woff2" crossorigin>
    {MARQUEUR_FIN_PRELOAD}"""

# Point d'ancrage du preload : juste avant la feuille de style.
# On matche sans le guillemet fermant pour que l'ancre reste valide
# même une fois l'URL versionnée (main.css?v=xxxxxxxx).
ANCRE_CSS = '<link rel="stylesheet" href="/styles/main.css'

# --- Versionnement des assets (cache-busting) ---
# Empreinte du CONTENU, pas la date de modification : Git ne conserve pas
# les mtime, donc chaque déploiement Hostinger casserait le cache pour rien.
MOTIF_ASSET = re.compile(
    r'(href|src)="(/styles/[^"?]+\.css|/scripts/[^"?]+\.js)(?:\?v=[^"]*)?"'
)

_cache_empreintes = {}


def empreinte(chemin_url):
    """Hash court du contenu d'un fichier local, à partir de son URL absolue."""
    if chemin_url in _cache_empreintes:
        return _cache_empreintes[chemin_url]
    chemin_disque = os.path.join(RACINE, chemin_url.lstrip("/"))
    try:
        with open(chemin_disque, "rb") as f:
            h = hashlib.md5(f.read()).hexdigest()[:8]
    except FileNotFoundError:
        print(f"  ⚠️  Asset introuvable, non versionné : {chemin_url}")
        h = None
    _cache_empreintes[chemin_url] = h
    return h


def versionner_assets(contenu):
    """Ajoute ou met à jour ?v=<hash> sur les CSS et JS locaux."""
    def remplacer(match):
        attribut, chemin_url = match.group(1), match.group(2)
        h = empreinte(chemin_url)
        if h is None:
            return f'{attribut}="{chemin_url}"'
        return f'{attribut}="{chemin_url}?v={h}"'

    contenu_maj, nb = MOTIF_ASSET.subn(remplacer, contenu)
    return contenu_maj, nb > 0


# --- Mesure d'audience : Umami (sans cookie) ---
# Script injecté juste avant </head> sur toutes les pages. data-domains limite
# la mesure au vrai site : les aperçus en local (Live Server) ne comptent pas.
MARQUEUR_DEBUT_UMAMI = "<!-- SWATT: mesure d'audience (Umami) -->"
MARQUEUR_FIN_UMAMI = "<!-- /SWATT: mesure d'audience (Umami) -->"
UMAMI_ID = "0fbc779d-ef55-4c09-9c81-28b7e52e9c40"

SCRIPT_UMAMI = f"""{MARQUEUR_DEBUT_UMAMI}
    <script defer src="https://cloud.umami.is/script.js" data-website-id="{UMAMI_ID}" data-domains="www.swatt-landes.fr,swatt-landes.fr"></script>
    {MARQUEUR_FIN_UMAMI}"""

# Clics mesurés comme « événements » Umami : appel, e-mail, simulateur,
# contact. On ajoute data-umami-event sur les liens concernés ; le script
# Umami s'occupe du reste (il attend l'envoi avant de changer de page).
EVENEMENTS_LIENS = [
    (re.compile(r'href="tel:'), "Appel téléphone"),
    (re.compile(r'href="mailto:'), "Clic e-mail"),
    (re.compile(r'href="/simulateur\.html"'), "Clic simulateur"),
    (re.compile(r'href="/contact\.html"'), "Clic contact"),
]
MOTIF_BALISE_A = re.compile(r"<a\s[^>]*>")


def marquer_evenements(contenu):
    """Ajoute data-umami-event sur les liens à suivre (idempotent)."""
    def remplacer(match):
        balise = match.group(0)
        if "data-umami-event" in balise:
            return balise
        for motif, nom in EVENEMENTS_LIENS:
            if motif.search(balise):
                return balise[:2] + f' data-umami-event="{nom}"' + balise[2:]
        return balise
    return MOTIF_BALISE_A.sub(remplacer, contenu)


# --- Données structurées FAQPage, générées depuis la FAQ visible ---
# Pour les pages prestations, le JSON-LD FAQPage est reconstruit à chaque
# build à partir des <details class="faq__item"> de la page : la FAQ
# visible et les données lues par Google ne peuvent plus diverger.
# (faq.html et aides-panneaux-solaires.html gèrent leur FAQPage à la main.)
PAGES_FAQ_AUTO = [
    "panneaux-solaires.html",
    "panneaux-solaires-sanguinet.html",
    "panneaux-solaires-parentis-en-born.html",
    "climatisation.html",
    "climatisation-gainable.html",
    "thermodynamique.html",
]
MARQUEUR_DEBUT_FAQ = "<!-- SWATT: FAQPage générée par build.py -->"
MARQUEUR_FIN_FAQ = "<!-- /SWATT: FAQPage générée par build.py -->"
MOTIF_FAQ_ITEM = re.compile(
    r'<summary class="faq__question">(.*?)<svg.*?</summary>\s*'
    r'<p class="faq__reponse">(.*?)</p>', re.S)


def texte_brut(fragment):
    import html as _html
    sans_balises = re.sub(r"<[^>]+>", "", fragment)
    return re.sub(r"\s+", " ", _html.unescape(sans_balises)).strip()


def bloc_faq_jsonld(contenu):
    import json
    questions = [
        {"@type": "Question", "name": texte_brut(q),
         "acceptedAnswer": {"@type": "Answer", "text": texte_brut(r)}}
        for q, r in MOTIF_FAQ_ITEM.findall(contenu)
    ]
    if not questions:
        return None
    donnees = {"@context": "https://schema.org", "@type": "FAQPage",
               "mainEntity": questions}
    corps = json.dumps(donnees, ensure_ascii=False, indent=2)
    corps = "\n".join("    " + l for l in corps.splitlines())
    return (f'{MARQUEUR_DEBUT_FAQ}\n    <script type="application/ld+json">\n'
            f'{corps}\n    </script>\n    {MARQUEUR_FIN_FAQ}')


def header_pour_page(chemin_relatif):
    """Retourne le HTML du header avec aria-current="page" ajouté
    sur le(s) lien(s) qui pointent vers la page courante — sauf le
    lien bascule du menu déroulant "Nos prestations", qui ne se
    marque jamais lui-même."""
    cible = f'/{chemin_relatif}'

    def ajouter_aria_current(match):
        balise_a = match.group(0)
        if 'nav__link--dropdown' in balise_a or 'nav__logo' in balise_a:
            return balise_a  # le lien bascule et le logo ne se marquent jamais
        if 'aria-current' in balise_a:
            return balise_a  # déjà présent, on ne double pas
        return balise_a[:-1] + ' aria-current="page">' if balise_a.endswith('>') else balise_a

    pattern = re.compile(
        r'<a href="' + re.escape(cible) + r'"[^>]*>'
    )
    return pattern.sub(ajouter_aria_current, HEADER_SRC)


def remplacer_bloc(contenu, balise_ouvrante, balise_fermante, remplacement):
    debut = contenu.find(balise_ouvrante)
    if debut == -1:
        return contenu, False
    fin = contenu.find(balise_fermante, debut)
    if fin == -1:
        return contenu, False
    fin += len(balise_fermante)
    return contenu[:debut] + remplacement + contenu[fin:], True


def injecter_bloc_head(contenu, marqueur_debut, marqueur_fin, bloc, ancre, avant=False):
    """Insère un bloc dans le <head> s'il est absent, ou le remplace en
    place s'il est déjà présent (idempotent).
    `avant=True` insère avant l'ancre, sinon juste après."""
    if marqueur_debut in contenu:
        return remplacer_bloc(contenu, marqueur_debut, marqueur_fin, bloc)

    pos = contenu.find(ancre)
    if pos == -1:
        return contenu, False

    if avant:
        return contenu[:pos] + bloc + "\n    " + contenu[pos:], True
    pos_insertion = pos + len(ancre)
    return contenu[:pos_insertion] + "\n    " + bloc + contenu[pos_insertion:], True


def traiter_fichier(chemin):
    nom_fichier = os.path.relpath(chemin, RACINE).replace(os.sep, "/")
    with open(chemin, encoding="utf-8") as f:
        contenu = f.read()

    header_final = header_pour_page(nom_fichier)

    contenu, ok_header = remplacer_bloc(
        contenu, '<header class="header">', '</header>', header_final
    )
    contenu, ok_footer = remplacer_bloc(
        contenu, '<footer class="footer">', '</footer>', FOOTER_SRC
    )
    contenu, ok_theme = injecter_bloc_head(
        contenu, MARQUEUR_DEBUT_THEME, MARQUEUR_FIN_THEME,
        SCRIPT_THEME, '<meta charset="UTF-8">'
    )
    contenu, ok_preload = injecter_bloc_head(
        contenu, MARQUEUR_DEBUT_PRELOAD, MARQUEUR_FIN_PRELOAD,
        PRELOAD_POLICES, ANCRE_CSS, avant=True
    )
    contenu, ok_version = versionner_assets(contenu)
    contenu, ok_umami = injecter_bloc_head(
        contenu, MARQUEUR_DEBUT_UMAMI, MARQUEUR_FIN_UMAMI,
        SCRIPT_UMAMI, "</head>", avant=True
    )
    contenu = marquer_evenements(contenu)
    if nom_fichier in PAGES_FAQ_AUTO:
        bloc_faq = bloc_faq_jsonld(contenu)
        if bloc_faq:
            contenu, _ = injecter_bloc_head(
                contenu, MARQUEUR_DEBUT_FAQ, MARQUEUR_FIN_FAQ,
                bloc_faq, MARQUEUR_DEBUT_UMAMI, avant=True
            )
        else:
            print(f"  ⚠️  {nom_fichier} : aucune question FAQ trouvée")

    if not ok_header:
        print(f"  ⚠️  {nom_fichier} : aucun <header class=\"header\"> trouvé, ignoré")
    if not ok_footer:
        print(f"  ⚠️  {nom_fichier} : aucun <footer class=\"footer\"> trouvé, ignoré")
    if not ok_theme:
        print(f"  ⚠️  {nom_fichier} : <meta charset=\"UTF-8\"> introuvable, script thème non injecté")
    if not ok_preload:
        print(f"  ⚠️  {nom_fichier} : lien vers main.css introuvable, preload non injecté")

    if not ok_umami:
        print(f"  ⚠️  {nom_fichier} : </head> introuvable, Umami non injecté")

    if ok_header or ok_footer or ok_theme or ok_preload or ok_version or ok_umami:
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(contenu)
        print(f"  ✓ {nom_fichier}")


# --- Sitemap : <lastmod> par empreinte de contenu ---
# Google se sert de <lastmod> pour savoir quelles pages revenir lire en
# priorité, à condition que la date soit fiable. On ne la change donc que
# quand le CONTENU d'une page change : <title>, meta description et <main>.
# Le header, le footer et les ?v= du cache-busting sont exclus, sinon une
# retouche de CSS ferait croire que les 13 pages ont changé le même jour.
#
# L'état (empreinte + date de chaque page) est gardé dans sitemap-etat.json,
# à commiter avec le reste : c'est la mémoire d'un build à l'autre.
SITEMAP = os.path.join(RACINE, "sitemap.xml")
ETAT_SITEMAP = os.path.join(RACINE, "sitemap-etat.json")
DOMAINE = "https://www.swatt-landes.fr"

MOTIF_URL = re.compile(r"(<url>\s*<loc>([^<]+)</loc>)(\s*<lastmod>[^<]*</lastmod>)?")
MOTIF_TITRE = re.compile(r"<title>.*?</title>", re.S)
MOTIF_DESC = re.compile(r'<meta name="description"[^>]*>')
MOTIF_MAIN = re.compile(r"<main\b.*?</main>", re.S)


def empreinte_contenu(chemin=None, texte=None):
    """Hash du contenu éditorial d'une page (titre + description + <main>).
    Accepte un chemin de fichier, ou directement le HTML via `texte`."""
    if texte is None:
        with open(chemin, encoding="utf-8") as f:
            texte = f.read()
    html = texte
    morceaux = []
    for motif in (MOTIF_TITRE, MOTIF_DESC, MOTIF_MAIN):
        m = motif.search(html)
        morceaux.append(m.group(0) if m else "")
    texte = "\n".join(morceaux)
    texte = re.sub(r"\?v=[0-9a-f]+", "", texte)   # neutralise le cache-busting
    texte = re.sub(r' data-umami-event="[^"]*"', "", texte)  # suivi des clics ≠ contenu
    texte = re.sub(r"\s+", " ", texte)            # neutralise l'indentation (Prettier)
    return hashlib.md5(texte.encode("utf-8")).hexdigest()


def date_initiale(chemin, h):
    """Date de départ pour une page jamais vue (premier build, ou page
    nouvelle) : la date du dernier commit Git qui l'a touchée si son contenu
    éditorial est identique à la version commitée, sinon aujourd'hui.
    On compare le contenu et pas le fichier : un simple changement de
    footer ne doit pas faire passer une page pour « modifiée »."""
    import subprocess
    from datetime import date
    rel = os.path.relpath(chemin, RACINE)
    try:
        version_commit = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=RACINE, capture_output=True, text=True, check=True
        ).stdout
        if empreinte_contenu(texte=version_commit) == h:
            jour = subprocess.run(
                ["git", "log", "-1", "--format=%cs", "--", rel],
                cwd=RACINE, capture_output=True, text=True, check=True
            ).stdout.strip()
            if jour:
                return jour
    except (OSError, subprocess.CalledProcessError):
        pass  # page absente du dernier commit, ou Git indisponible
    return date.today().isoformat()


def mettre_a_jour_sitemap():
    import json
    from datetime import date

    if not os.path.exists(SITEMAP):
        print("  ⚠️  sitemap.xml introuvable, lastmod non mis à jour")
        return
    try:
        with open(ETAT_SITEMAP, encoding="utf-8") as f:
            etat = json.load(f)
    except FileNotFoundError:
        etat = {}

    with open(SITEMAP, encoding="utf-8") as f:
        xml = f.read()

    aujourdhui = date.today().isoformat()
    changements = []

    def remplacer(match):
        debut_url, loc = match.group(1), match.group(2).strip()
        chemin_url = loc.replace(DOMAINE, "") or "/"
        fichier = chemin_url.lstrip("/")
        if fichier == "" or fichier.endswith("/"):
            fichier += "index.html"   # "/" → index.html, "/blog/" → blog/index.html
        chemin = os.path.join(RACINE, fichier)
        if not os.path.exists(chemin):
            print(f"  ⚠️  sitemap : {fichier} n'existe pas (URL {loc})")
            return match.group(0)

        h = empreinte_contenu(chemin)
        precedent = etat.get(fichier)
        if precedent is None:
            jour = date_initiale(chemin, h)
        elif precedent["hash"] != h:
            jour = aujourdhui
        else:
            jour = precedent["lastmod"]
        if precedent is None or precedent["hash"] != h:
            changements.append(f"{fichier} → {jour}")
        etat[fichier] = {"hash": h, "lastmod": jour}
        return f"{debut_url}\n    <lastmod>{jour}</lastmod>"

    xml = MOTIF_URL.sub(remplacer, xml)

    with open(SITEMAP, "w", encoding="utf-8") as f:
        f.write(xml)
    with open(ETAT_SITEMAP, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(etat.items())), f, ensure_ascii=False, indent=2)
        f.write("\n")

    if changements:
        print("Sitemap — lastmod mis à jour :")
        for c in changements:
            print(f"  ✓ {c}")
    else:
        print("Sitemap — aucun contenu modifié, lastmod inchangés.")


def main():
    # Pages à la racine + articles du blog (sous-dossier /blog/).
    fichiers = sorted(glob.glob(os.path.join(RACINE, "*.html")))
    fichiers += sorted(glob.glob(os.path.join(RACINE, "blog", "*.html")))
    print(f"Génération du header/footer sur {len(fichiers)} page(s)...")
    for chemin in fichiers:
        traiter_fichier(chemin)
    mettre_a_jour_sitemap()
    print("Terminé.")


if __name__ == "__main__":
    main()