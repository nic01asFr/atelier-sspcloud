"""Un projet de l'Atelier lui-même : montré en tête, désigné par la personne, défaire possible."""

from __future__ import annotations

from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.projects import PROJETS_SYSTEME, ProjectStore


def _magasin(tmp_path):
    reglages = AtelierSettings(work_dir=tmp_path)
    for nom in ("zeta", "alpha", "atelier-sspcloud"):
        (reglages.projects_dir / nom).mkdir(parents=True)
    return ProjectStore(reglages)


def test_le_projet_designe_passe_en_tete(tmp_path):
    magasin = _magasin(tmp_path)
    avant = [p.slug for p in magasin.list_projects() if p.kind == "code"]
    assert avant == ["alpha", "atelier-sspcloud", "zeta"]
    rec = magasin.patch("atelier-sspcloud", systeme=True)
    assert rec.systeme
    apres = [p.slug for p in magasin.list_projects() if p.kind == "code"]
    assert apres[0] == "atelier-sspcloud"


def test_on_peut_revenir_en_arriere(tmp_path):
    magasin = _magasin(tmp_path)
    magasin.patch("alpha", systeme=True)
    magasin.patch("alpha", systeme=False)
    assert not any(p.systeme for p in magasin.list_projects())


def test_les_projets_systeme_connus_le_sont_d_office(tmp_path):
    reglages = AtelierSettings(work_dir=tmp_path)
    (reglages.projects_dir / "atelier-gardiens").mkdir(parents=True)
    magasin = ProjectStore(reglages)
    assert "atelier-gardiens" in PROJETS_SYSTEME
    assert [p.systeme for p in magasin.list_projects() if p.slug == "atelier-gardiens"] == [True]
