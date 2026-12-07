"""Funzioni comuni: normalizzazione dei nomi e paesi delle zone Geofabrik."""
import re
import unicodedata

_NON = re.compile(r"[^0-9a-z]+")


def norm(s):
    """'Coop City!' -> 'coopcity'; 'Café Résumé' -> 'caferesume'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return _NON.sub("", s)


# Codici ISO dei paesi per i file Geofabrik (ultima parte del percorso)
SLUG_COUNTRY = {
    "france": ["fr", "fx"], "belgium": ["be"], "netherlands": ["nl"], "luxembourg": ["lu"], "monaco": ["mc"],
    "germany": ["de"], "switzerland": ["ch"], "austria": ["at"], "liechtenstein": ["li"], "slovenia": ["si"],
    "spain": ["es"], "portugal": ["pt"], "andorra": ["ad"], "azores": ["pt"],
    "great-britain": ["gb"], "ireland-and-northern-ireland": ["ie", "gb"], "isle-of-man": ["im"],
    "guernsey-jersey": ["gg", "je"],
    "norway": ["no"], "sweden": ["se"], "finland": ["fi"], "denmark": ["dk"], "iceland": ["is"],
    "faroe-islands": ["fo"],
    "poland": ["pl"], "czech-republic": ["cz"], "slovakia": ["sk"], "hungary": ["hu"],
    "croatia": ["hr"], "bosnia-herzegovina": ["ba"], "serbia": ["rs"], "montenegro": ["me"], "kosovo": ["xk"],
    "albania": ["al"], "macedonia": ["mk"], "bulgaria": ["bg"], "romania": ["ro"], "moldova": ["md"],
    "greece": ["gr"], "cyprus": ["cy"], "malta": ["mt"],
    "estonia": ["ee"], "latvia": ["lv"], "lithuania": ["lt"], "belarus": ["by"], "ukraine": ["ua"],
}
EUROPE_REGIONS = {"150", "155", "039", "151", "154", "eu"}
US_REGIONS = {"021", "019", "003", "conus", "us"}


def zone_codes(parts):
    """Paesi e regioni (codici usati dal Name Suggestion Index) coperti da una zona."""
    countries = set()
    regions = {"001"}
    for p in parts:
        if p.startswith("europe/italy/"):
            countries.add("it")
            regions |= EUROPE_REGIONS
        elif p.startswith("north-america/us/"):
            countries.add("us")
            regions |= US_REGIONS
        elif p.startswith("europe/"):
            countries.update(SLUG_COUNTRY.get(p.split("/")[-1], []))
            regions |= EUROPE_REGIONS
    return countries, regions
