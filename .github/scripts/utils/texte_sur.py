# utils/texte_sur.py
"""Écriture dans les fiches des textes reçus de l'extérieur (Meetup, formulaires).

Règle : un texte reste un texte ; seules les adresses http(s) deviennent des liens.
"""
import re
from urllib.parse import quote

# Caractères qui ont un sens en HTML, en markdown ou pour docsify.
# Ils sont écrits sous forme d'entités : le navigateur les affiche tels quels.
_TOUJOURS = r"<>\\`|\[\]{"
_SELON_LE_CONTEXTE = (
    r"&(?=#?\w+;)"                  # début d'une entité
    r"|:(?=[\w+\-/\\])"             # adresse, emoji, réglage docsify
    r"|(?<=[Ww]{3})\."              # adresse en www.
    r"|(?<=[\w.+-])@(?=[\w-])"      # adresse de courriel
    r"|#(?=#*\s*$)"                 # dièse final d'un titre
)
_A_ECHAPPER = re.compile(f"[{_TOUJOURS}*_~]|{_SELON_LE_CONTEXTE}")
_A_ECHAPPER_HORS_STYLE = re.compile(f"[{_TOUJOURS}]|{_SELON_LE_CONTEXTE}")

_SAUTS = re.compile(r"[\t\n\v\f\r\x1c-\x1f\x85\u2028\u2029]+")
_CONTROLES = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f]")

_ADRESSE = re.compile(r"(?:https?://|www\.)[^/?#]", re.IGNORECASE)
_INTERDITS_ADRESSE = re.compile(r"""[\s\x00-\x1f\x7f-\x9f<>"'`|\\{}\[\]^*]""")

_COURRIEL = r"[A-Za-z0-9._+-]+@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+"
_ADRESSE_NUE = r"""(?:https?://|www\.)[^\s<>"'`|\\\[\]{}]+"""
_NUS = re.compile(f"(?P<adresse>{_ADRESSE_NUE})|(?P<courriel>{_COURRIEL})", re.IGNORECASE)
_MISE_EN_FORME = re.compile(
    r"(?P<code>`+)(?P<contenu>.+?)(?<!`)(?P=code)(?!`)"
    r"|(?P<image>!)?\[(?P<libelle>[^\[\]]*)\]\(\s*<?(?P<cible>[^\s<>]*?)>?"
    r"""(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)"""
    f"|{_NUS.pattern}",
    re.IGNORECASE,
)
_CHEMIN_DU_SITE = re.compile(r"(?!//)[\w\-./#?=&%]+")
_DEBUT_DE_BLOC = re.compile(r"(?:\s*(?:>|#{1,6}(?=\s)|[-*+](?=\s)|\d{1,9}[.)](?=\s)))*\s*")


def _entite(trouve):
    return f"&#{ord(trouve.group())};"


def texte(valeur, mise_en_forme=False) -> str:
    """Un texte sur une ligne, affiché tel quel.

    Avec mise_en_forme, le gras, l'italique et le barré restent actifs.
    """
    propre = _CONTROLES.sub("", _SAUTS.sub(" ", str(valeur)))
    motif = _A_ECHAPPER_HORS_STYLE if mise_en_forme else _A_ECHAPPER
    return motif.sub(_entite, propre)


def adresse(valeur, dans_un_lien=False):
    """L'adresse web prête à écrire, ou None si ce n'en est pas une.

    dans_un_lien : l'adresse sera la cible d'un lien markdown.
    """
    valeur = str(valeur).strip()
    if not _ADRESSE.match(valeur):
        return None
    valeur = _INTERDITS_ADRESSE.sub(lambda t: quote(t.group(), safe="") if t.group() != "*" else "%2A", valeur)
    if dans_un_lien:
        valeur = valeur.replace("(", "%28").replace(")", "%29")
    return valeur


def _cible_de_lien(cible):
    if cible.lower().startswith("mailto:"):
        return cible if re.fullmatch(f"mailto:{_COURRIEL}", cible, re.IGNORECASE) else None
    if cible.lower().startswith(("http://", "https://")):
        return adresse(cible, dans_un_lien=True)
    return cible if _CHEMIN_DU_SITE.fullmatch(cible) else None


def en_ligne(valeur, mise_en_forme=False) -> str:
    """Un texte sur une ligne dont les adresses web et les courriels restent cliquables.

    Avec mise_en_forme : gras, italique, code et liens [libellé](adresse) aussi.
    """
    valeur = _CONTROLES.sub("", _SAUTS.sub(" ", str(valeur)))
    motif = _MISE_EN_FORME if mise_en_forme else _NUS
    morceaux, fin = [], 0
    for trouve in motif.finditer(valeur):
        parts = trouve.groupdict()
        ecrit, suite = None, trouve.end()
        if parts.get("code"):
            ecrit = f"<code>{texte(parts['contenu'])}</code>"
        elif parts.get("libelle") is not None:
            cible = _cible_de_lien(parts["cible"])
            if cible:
                # pas d'image venue d'ailleurs : elle devient un lien
                point = "&#33;" if parts["image"] else ""
                ecrit = f"{point}[{texte(parts['libelle'], True)}]({cible})"
        elif parts.get("courriel"):
            ecrit = parts["courriel"]
        else:
            # la ponctuation finale ne fait pas partie de l'adresse
            nue = parts["adresse"].rstrip("*_~.,;:!?")
            ecrit, suite = adresse(nue), trouve.start() + len(nue)
        if ecrit is None:
            continue
        morceaux.append(texte(valeur[fin:trouve.start()], mise_en_forme))
        morceaux.append(ecrit)
        fin = suite
    morceaux.append(texte(valeur[fin:], mise_en_forme))
    return "".join(morceaux)


def paragraphes(valeur) -> str:
    """Un texte de plusieurs lignes avec la mise en forme ordinaire de markdown.

    Titres, listes, citations, gras, italique, code et liens ; le reste est affiché en texte.
    """
    lignes = []
    for ligne in re.split(r"\r\n|[\r\n\u2028\u2029]", str(valeur)):
        debut = _DEBUT_DE_BLOC.match(ligne).group()
        reste = ligne[len(debut):]
        if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", ligne):
            lignes.append(ligne.strip())
            continue
        ecrit = en_ligne(reste, mise_en_forme=True)
        if ecrit.startswith("~~~"):
            ecrit = "&#126;" + ecrit[1:]
        lignes.append(debut + ecrit)
    return "\n".join(lignes)
