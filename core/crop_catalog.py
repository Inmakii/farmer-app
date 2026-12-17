"""Common crops of Polish farms, added to the shared crop catalog by
`manage.py seed_crops` (run on every start, see docker-entrypoint.sh).

Names are stored as data in Polish, like the crops users add themselves.
Each crop gets its group (Crop.Category), shown and filtered in the crop list.
"""

CROP_GROUPS = {
    "CEREALS": (
        "Pszenica", "Żyto", "Jęczmień", "Owies", "Pszenżyto", "Orkisz",
        "Gryka", "Proso", "Kukurydza", "Kukurydza na kiszonkę", "Sorgo",
    ),
    "OILSEEDS": (
        "Rzepak", "Rzepik", "Słonecznik", "Len oleisty", "Soja", "Gorczyca", "Mak",
    ),
    "LEGUMES": (
        "Groch", "Bobik", "Łubin", "Fasola", "Wyka", "Soczewica",
    ),
    "ROOT": (
        "Ziemniaki", "Burak cukrowy", "Burak pastewny", "Konopie włókniste",
        "Tytoń", "Chmiel",
    ),
    "FODDER": (
        "Lucerna", "Koniczyna", "Trawy na zielonkę", "Mieszanka zbożowo-strączkowa",
        "Łąka / pastwisko",
    ),
    "VEGETABLES": (
        "Marchew", "Cebula", "Czosnek", "Kapusta", "Kalafior", "Brokuł",
        "Pomidor", "Ogórek", "Papryka", "Pietruszka", "Seler", "Por",
        "Burak ćwikłowy", "Sałata", "Dynia", "Cukinia", "Szparagi",
    ),
    "FRUIT": (
        "Truskawki", "Maliny", "Porzeczki", "Borówka amerykańska", "Aronia",
        "Jabłonie", "Grusze", "Śliwy", "Wiśnie", "Czereśnie",
    ),
}


def catalog():
    """(name, Crop.Category value) pairs of the whole catalog."""
    return [(name, group) for group, names in CROP_GROUPS.items() for name in names]
