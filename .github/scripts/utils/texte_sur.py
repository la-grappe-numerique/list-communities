# utils/texte_sur.py
"""Écriture dans les fiches des textes reçus de l'extérieur (Meetup, formulaires).

Règle : un texte reste un texte ; seules les adresses web reconnues sont
écrites comme des adresses.

Les motifs doivent rester en temps proportionnel à la longueur du texte.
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
    r"|(?<!#)#+(?=\s*$)"            # dièses à la fin d'un titre
)
_A_ECHAPPER = re.compile(f"[{_TOUJOURS}*_~]|{_SELON_LE_CONTEXTE}")

_SAUTS = re.compile(r"[\t\n\v\f\r\x1c-\x1f\x85\u2028\u2029]+")
_CONTROLES = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f]")

_ADRESSE = re.compile(r"(?:https?://|www\.)[^/?#]", re.IGNORECASE)
_INTERDITS_ADRESSE = re.compile(r"""[\s\x00-\x1f\x7f-\x9f<>"'`|\\{}\[\]^*]""")


def _entite(trouve):
    return "".join(f"&#{ord(c)};" for c in trouve.group())


def texte(valeur) -> str:
    """Un texte sur une ligne, affiché tel quel."""
    propre = _CONTROLES.sub("", _SAUTS.sub(" ", str(valeur)))
    return _A_ECHAPPER.sub(_entite, propre)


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
