"""Település → megye (Profession.hu-régió) megfeleltetés.

A Profession.hu-n csak megyére lehet szűrni, településre nem (a városnév a keresési címből
egyszerűen kimarad, és országos találati lista jön). Ezért ha a felhasználó csak települést ad
meg, a település megyéjére keresünk, a települést pedig a böngészőügynök és a kód szűri.

A nagyobb településeket ez a táblázat ismeri (modellhívás nélkül, a mock módban is); a többihez
a böngészőügynök a modellt kérdezi (lásd agents/browser_scout.guess_region).
"""

from __future__ import annotations

import unicodedata


def fold(text: str) -> str:
    """Kisbetűs, ékezet nélküli alak az összehasonlításhoz („Győr” = „gyor”)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char)).strip()


_TOWNS: dict[str, str] = {
    "budapest": "budapest",
    "bacs-kiskun": "kecskemet baja kiskunfelegyhaza kiskunhalas kalocsa kiskoros kiskunmajsa lajosmizse "
    "kunszentmiklos tiszakecske izsak solt",
    "baranya": "pecs komlo mohacs szigetvar siklos harkany boly pecsvarad",
    "bekes": "bekescsaba gyula oroshaza bekes szarvas mezobereny gyomaendrod szeghalom mezokovacshaza battonya",
    "borsod-abauj-zemplen": "miskolc ozd kazincbarcika mezokovesd tiszaujvaros satoraljaujhely edeleny szerencs "
    "sajoszentpeter encs tokaj",
    "csongrad-csanad": "szeged hodmezovasarhely mako csongrad szentes kistelek mindszent",
    "fejer": "szekesfehervar dunaujvaros mor sarbogard bicske gardony enying polgardi",
    "gyor-moson-sopron": "gyor sopron mosonmagyarovar csorna kapuvar pannonhalma",
    "hajdu-bihar": "debrecen hajduboszormeny hajduszoboszlo berettyoujfalu balmazujvaros hajdunanas "
    "puspokladany hajduhadhaz polgar",
    "heves": "eger gyongyos hatvan fuzesabony heves petervasara",
    "jasz-nagykun-szolnok": "szolnok jaszbereny torokszentmiklos karcag mezotur kisujszallas tiszafured "
    "kunszentmarton turkeve martfu",
    "komarom-esztergom": "tatabanya esztergom tata komarom oroszlany dorog kisber labatlan nyergesujfalu",
    "nograd": "salgotarjan balassagyarmat paszto batonyterenye retsag szecseny",
    "pest": "erd cegled godollo vac szentendre budaors dunakeszi szigetszentmiklos gyal monor nagykoros "
    "vecses dunaharaszti budakeszi torokbalint biatorbagy gyomro dabas fot veresegyhaz pomaz "
    "szigethalom ullo ocsa nagykata abony aszod",
    "somogy": "kaposvar siofok marcali nagyatad barcs fonyod balatonboglar tab csurgo balatonlelle",
    "szabolcs-szatmar-bereg": "nyiregyhaza kisvarda mateszalka nyirbator tiszavasvari fehergyarmat ujfeherto "
    "nagykallo baktaloranthaza csenger kemecse",
    "tolna": "szekszard paks dombovar bonyhad tolna tamasi dunafoldvar",
    "vas": "szombathely sarvar kormend koszeg celldomolk szentgotthard vasvar csepreg",
    "veszprem": "veszprem papa ajka balatonfured varpalota tapolca zirc sumeg balatonalmadi devecser herend",
    "zala": "zalaegerszeg nagykanizsa keszthely lenti heviz zalaszentgrot letenye zalalovo",
}
_TOWN_REGION = {town: region for region, towns in _TOWNS.items() for town in towns.split()}


def known_region(city: str) -> str:
    """A település megyéjének azonosítója (pl. „Nagykanizsa” → "zala"), ha a táblázat ismeri; különben ""."""
    name = fold(city)
    if name.startswith("budapest") or name in {"bp", "bp."}:
        return "budapest"
    return _TOWN_REGION.get(name, "")
