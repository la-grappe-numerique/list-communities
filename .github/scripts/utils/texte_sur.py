# utils/texte_sur.py
"""Écriture dans les fiches des textes reçus de l'extérieur (Meetup, formulaires).

Règle : un texte reste un texte ; seules les adresses reconnues (web, courriel,
téléphone, chemin du site) deviennent des liens.

Les motifs doivent rester en temps proportionnel à la longueur du texte.
"""
import re
from bisect import bisect_left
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
_A_ECHAPPER_HORS_STYLE = re.compile(f"[{_TOUJOURS}]|{_SELON_LE_CONTEXTE}")

_SAUTS = re.compile(r"[\t\n\v\f\r\x1c-\x1f\x85\u2028\u2029]+")
_CONTROLES = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f]")

_ADRESSE = re.compile(r"(?:https?://|www\.)[^/?#]", re.IGNORECASE)
_INTERDITS_ADRESSE = re.compile(r"""[\s\x00-\x1f\x7f-\x9f<>"'`|\\{}\[\]^*]""")

_COURRIEL = r"[A-Za-z0-9._+-]+@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+"
_ADRESSE_NUE = r"""(?:https?://|www\.)[^\s<>"'`|\\\[\]{}]+"""
# Une adresse entre chevrons, sinon nue. Un courriel n'est cherché qu'au début d'un mot.
_NUS = re.compile(
    rf"""<(?P<chevron>(?:https?://|mailto:|tel:)[^\s<>"`\\]*|{_COURRIEL})>"""
    rf"|(?P<adresse>{_ADRESSE_NUE})|(?<![A-Za-z0-9._+-])(?P<courriel>{_COURRIEL})",
    re.IGNORECASE,
)
# cible d'un lien : des parenthèses par paires sont admises
_CIBLE = r"[^\s<>()]*(?:\([^\s<>()]*\)[^\s<>()]*)*"
_MISE_EN_FORME = re.compile(
    r"(?P<code>(?<!`)`+)"
    r"|(?P<image>!)?\[(?P<libelle>[^\[\]]*)\]"
    rf"(?:\(\s*(?!\s)<?(?P<cible>{_CIBLE})>?"
    r"""(?:(?<=[^\s(])\s+(?:"[^"]*"|'[^']*'))?\s*\)"""
    r"|\[(?P<reference>[^\[\]]*)\])?"
    f"|{_NUS.pattern}",
    re.IGNORECASE,
)
_DEFINITION = re.compile(
    r" {0,3}\[(?P<nom>[^\[\]]+)\]:[ \t]*(?:<(?P<chevron>[^\s<>]*)>|(?P<cible>[^\s<>]+))"
    r"""(?:[ \t]+(?:"[^"]*"|'[^']*'|\([^()]*\)))?[ \t]*"""
)
_MAILTO = re.compile(rf"mailto:{_COURRIEL}(?:\?[\w.~%+=&,;:!/-]*)?", re.IGNORECASE | re.ASCII)
_TELEPHONE = re.compile(r"tel:\+?[0-9][0-9.-]*", re.IGNORECASE)
_PONCTUATION_PUIS_BLANC = re.compile(r"[*_~.,;:!?]*(?!\S)")
_CHEMIN_DU_SITE = re.compile(r"(?!//)[\w\-./#?=&%]+")
_DEBUT_DE_BLOC = re.compile(r"(?:\s*(?:>|#{1,6}(?=\s)|[-*+](?=\s)|\d{1,9}[.)](?=\s)))*\s*")


def _entite(trouve):
    return "".join(f"&#{ord(c)};" for c in trouve.group())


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
    """La cible prête à écrire, ou None si elle n'est pas reconnue."""
    schema = cible.lower()
    if schema.startswith("mailto:"):
        return cible if _MAILTO.fullmatch(cible) else None
    if schema.startswith("tel:"):
        return cible if _TELEPHONE.fullmatch(cible) else None
    if schema.startswith(("http://", "https://")):
        return adresse(cible, dans_un_lien=True)
    return cible if _CHEMIN_DU_SITE.fullmatch(cible) else None


def _entre_chevrons(contenu):
    if contenu.lower().startswith(("http://", "https://")):
        ecrit = adresse(contenu)
    elif ":" in contenu:
        ecrit = _cible_de_lien(contenu)
    else:
        ecrit = contenu  # courriel
    return f"<{ecrit}>" if ecrit else None


def _adresse_nue(valeur, debut, trouvee):
    """L'adresse écrite et la position où elle s'arrête."""
    # la ponctuation finale et les parenthèses en trop n'en font pas partie
    nue = trouvee.rstrip("*_~.,;:!?")
    en_trop = nue.count(")") - nue.count("(")
    fin = len(nue)
    while fin and (nue[fin - 1] in "*_~.,;:!?" or (nue[fin - 1] == ")" and en_trop > 0)):
        en_trop -= nue[fin - 1] == ")"
        fin -= 1
    nue = nue[:fin]
    suite = debut + fin
    ecrit = adresse(nue)
    # collée à un caractère écrit en entité, elle l'avalerait : on la délimite
    if ecrit and not _PONCTUATION_PUIS_BLANC.match(valeur, suite):
        if nue.lower().startswith("www."):
            ecrit = f"[{texte(nue)}](http://{adresse(nue, dans_un_lien=True)})"
        else:
            ecrit = f"<{ecrit}>"
    return ecrit, suite


def _nom_de_reference(nom):
    return " ".join(nom.split()).casefold()


def en_ligne(valeur, mise_en_forme=False, references=None, utilisees=None) -> str:
    """Un texte sur une ligne dont les adresses web et les courriels restent cliquables.

    Avec mise_en_forme : gras, italique, code et liens [libellé](adresse) aussi.
    references : cibles des liens par référence ; les noms servis vont dans utilisees.
    """
    valeur = _CONTROLES.sub("", _SAUTS.sub(" ", str(valeur)))
    motif = _MISE_EN_FORME if mise_en_forme else _NUS
    references = references or {}
    # positions des suites d'accents graves, par longueur
    graves = {}
    for suite_de_graves in re.finditer("`+", valeur):
        graves.setdefault(len(suite_de_graves.group()), []).append(suite_de_graves.start())
    morceaux, fin, position = [], 0, 0
    while trouve := motif.search(valeur, position):
        parts = trouve.groupdict()
        ecrit, suite = None, trouve.end()
        position = trouve.end()
        if parts.get("code"):
            longueur = len(parts["code"])
            fermetures = graves[longueur] if longueur in graves else []
            i = bisect_left(fermetures, trouve.end())
            if i < len(fermetures):
                ecrit = f"<code>{texte(valeur[trouve.end():fermetures[i]])}</code>"
                suite = position = fermetures[i] + longueur
        elif parts.get("libelle") is not None:
            if parts["cible"] is not None:
                cible = _cible_de_lien(parts["cible"])
            else:
                nom = _nom_de_reference(parts["reference"] or parts["libelle"])
                cible = references.get(nom)
                if cible:
                    utilisees.add(nom)
                else:
                    # pas un lien : ce qu'il y a entre les crochets reste à lire
                    position = trouve.start() + 1
            if cible:
                # pas d'image venue d'ailleurs : elle devient un lien
                point = "&#33;" if parts["image"] else ""
                ecrit = f"{point}[{texte(parts['libelle'], True)}]({cible})"
        elif parts.get("chevron"):
            ecrit = _entre_chevrons(parts["chevron"])
            if ecrit is None:
                position = trouve.start() + 1
        elif parts.get("courriel"):
            ecrit = parts["courriel"]
        else:
            ecrit, suite = _adresse_nue(valeur, trouve.start(), parts["adresse"])
        if ecrit is None:
            continue
        morceaux.append(texte(valeur[fin:trouve.start()], mise_en_forme))
        morceaux.append(ecrit)
        fin = suite
    morceaux.append(texte(valeur[fin:], mise_en_forme))
    return "".join(morceaux)


def _definitions(lignes):
    """Les définitions de liens par référence : {numéro de ligne: nom}, {nom: cible}."""
    de_ligne, cibles = {}, {}
    for n, ligne in enumerate(lignes):
        # comme en markdown, une définition n'interrompt pas un paragraphe
        if n and lignes[n - 1].strip() and n - 1 not in de_ligne:
            continue
        trouve = _DEFINITION.fullmatch(ligne)
        if not trouve:
            continue
        cible = _cible_de_lien(trouve["chevron"] or trouve["cible"] or "")
        if cible:
            nom = _nom_de_reference(trouve["nom"])
            de_ligne[n] = nom
            cibles.setdefault(nom, cible)
    return de_ligne, cibles


def paragraphes(valeur) -> str:
    """Un texte de plusieurs lignes avec la mise en forme ordinaire de markdown.

    Titres, listes, citations, gras, italique, code et liens ; le reste est affiché en texte.
    """
    sources = re.split(r"\r\n|[\r\n\u2028\u2029]", str(valeur))
    definitions, references = _definitions(sources)
    utilisees = set()
    lignes = []
    for n, ligne in enumerate(sources):
        debut = _DEBUT_DE_BLOC.match(ligne).group()
        reste = ligne[len(debut):]
        if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", ligne):
            lignes.append(ligne.strip())
            continue
        ecrit = en_ligne(reste, True, None if n in definitions else references, utilisees)
        if ecrit.startswith("~~~"):
            ecrit = "&#126;" + ecrit[1:]
        lignes.append(debut + ecrit)
    # une définition qui a servi ne s'affiche pas
    return "\n".join("" if definitions.get(n) in utilisees else ligne for n, ligne in enumerate(lignes))
