"""Dessine les icônes de l'Atelier : la marque maison à quatre briques.

En haut à gauche la couleur du service (l'orange d'Anthropic), trois briques au
bleu de la marque dont la dernière atténuée, comme l'entête (css/app.css,
`.marque`). Un PNG ne lit pas de variable CSS : les valeurs sont recopiées ici.
Demande Pillow ; à relancer si la marque change.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageColor, ImageDraw

DOSSIER = Path(__file__).resolve().parents[1] / "atelier-src" / "mcp_gateway" / "atelier" / "web" / "icons"
FOND = "#FFFFFF"  # --kit-fond, clair
BLEU = "#3E5DE7"  # le bleu de la marque
COIN = "#D97757"  # l'orange d'Anthropic
ATTENUE = 0.55  # la brique en bas à droite
# (rang, colonne) : couleur et opacité, dans l'ordre de lecture.
BRIQUES = {(0, 0): (COIN, 1.0), (0, 1): (BLEU, 1.0), (1, 0): (BLEU, 1.0), (1, 1): (BLEU, ATTENUE)}
FINESSE = 4  # dessiné en grand puis réduit, pour des bords nets


def _melange(couleur: str, fond: str, opacite: float) -> str:
    """L'opacité appliquée d'avance sur le fond, qui est opaque."""
    dessus, dessous = ImageColor.getrgb(couleur), ImageColor.getrgb(fond)
    return "#%02X%02X%02X" % tuple(round(a * opacite + b * (1 - opacite)) for a, b in zip(dessus, dessous))


def icone(cote: int, *, part: float, arrondi: float) -> Image.Image:
    """`part` : largeur de la marque dans l'icône ; `arrondi` : des coins du fond."""
    grand = cote * FINESSE
    image = Image.new("RGBA", (grand, grand), (0, 0, 0, 0))
    dessin = ImageDraw.Draw(image)
    dessin.rounded_rectangle((0, 0, grand - 1, grand - 1), radius=round(grand * arrondi), fill=FOND)
    # Deux briques de 7 et un intervalle de 2, rayon 1,5 : l'entête, agrandi.
    unite = grand * part / 16
    origine = (grand - 16 * unite) / 2
    for (rang, colonne), (couleur, opacite) in BRIQUES.items():
        x = origine + colonne * 9 * unite
        y = origine + rang * 9 * unite
        dessin.rounded_rectangle(
            (round(x), round(y), round(x + 7 * unite), round(y + 7 * unite)),
            radius=round(1.5 * unite),
            fill=_melange(couleur, FOND, opacite),
        )
    return image.resize((cote, cote), Image.LANCZOS)


def favicon_vectoriel() -> str:
    """La même marque en SVG : nette à toutes les tailles d'onglet."""
    briques = "".join(
        f'<rect x="{6 + colonne * 9}" y="{6 + rang * 9}" width="7" height="7" rx="1.5" '
        f'fill="{couleur}"' + (f' opacity="{opacite}"' if opacite < 1 else "") + "/>"
        for (rang, colonne), (couleur, opacite) in BRIQUES.items()
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 28 28">'
        f'<rect width="28" height="28" rx="6" fill="{FOND}"/>{briques}</svg>\n'
    )


def main() -> None:
    (DOSSIER / "favicon.svg").write_text(favicon_vectoriel(), encoding="utf-8", newline="\n")
    # À 16 px la marque prend presque tout le carré, sinon elle se perd.
    icone(64, part=0.72, arrondi=0.2).save(DOSSIER / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    icone(192, part=0.62, arrondi=0.2).save(DOSSIER / "icon-192.png", optimize=True)
    icone(512, part=0.62, arrondi=0.2).save(DOSSIER / "icon-512.png", optimize=True)
    # Fond plein : le système découpe lui-même. La marque tient dans la zone sûre.
    icone(512, part=0.52, arrondi=0).convert("RGB").save(DOSSIER / "icon-maskable-512.png", optimize=True)
    icone(180, part=0.6, arrondi=0).convert("RGB").save(DOSSIER / "apple-touch-icon.png", optimize=True)


if __name__ == "__main__":
    main()
