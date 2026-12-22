"""Dessine les icônes de l'Atelier : la marque à quatre briques, le coin en orange.

Mêmes proportions que la marque de l'entête (css/app.css, `.marque`) et mêmes
couleurs en thème sombre. Un PNG ne lit pas de variable CSS : les valeurs sont
recopiées ici. Demande Pillow ; à relancer si la marque change.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

DOSSIER = Path(__file__).resolve().parents[1] / "atelier-src" / "mcp_gateway" / "atelier" / "web" / "icons"
FOND = "#130E09"  # --kit-fond, sombre
BRIQUE = "#6084FF"  # --kit-accent, sombre
COIN = "#D97757"  # l'orange d'Anthropic
FINESSE = 4  # dessiné en grand puis réduit, pour des bords nets


def icone(cote: int, *, part: float, arrondi: float) -> Image.Image:
    """`part` : largeur de la marque dans l'icône ; `arrondi` : des coins du fond."""
    grand = cote * FINESSE
    image = Image.new("RGBA", (grand, grand), (0, 0, 0, 0))
    dessin = ImageDraw.Draw(image)
    dessin.rounded_rectangle((0, 0, grand - 1, grand - 1), radius=round(grand * arrondi), fill=FOND)
    # Deux briques de 7 et un intervalle de 2, rayon 1,5 : l'entête, agrandi.
    unite = grand * part / 16
    origine = (grand - 16 * unite) / 2
    for rang in range(2):
        for colonne in range(2):
            x = origine + colonne * 9 * unite
            y = origine + rang * 9 * unite
            dessin.rounded_rectangle(
                (round(x), round(y), round(x + 7 * unite), round(y + 7 * unite)),
                radius=round(1.5 * unite),
                fill=COIN if (rang, colonne) == (1, 1) else BRIQUE,
            )
    return image.resize((cote, cote), Image.LANCZOS)


def main() -> None:
    icone(192, part=0.62, arrondi=0.2).save(DOSSIER / "icon-192.png", optimize=True)
    icone(512, part=0.62, arrondi=0.2).save(DOSSIER / "icon-512.png", optimize=True)
    # Fond plein : le système découpe lui-même. La marque tient dans la zone sûre.
    icone(512, part=0.52, arrondi=0).convert("RGB").save(DOSSIER / "icon-maskable-512.png", optimize=True)
    icone(180, part=0.6, arrondi=0).convert("RGB").save(DOSSIER / "apple-touch-icon.png", optimize=True)


if __name__ == "__main__":
    main()
