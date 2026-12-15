"""English species names by Gen 3 INTERNAL species id (what the ROM and the
save use). 1-251 equal the National Dex; 252-276 are unused placeholders;
277-411 are the Hoenn species in the games' internal order (pokeemerald
include/constants/species.h), which differs from the National Dex order."""

_KANTO_JOHTO = """
Bulbasaur Ivysaur Venusaur Charmander Charmeleon Charizard Squirtle Wartortle Blastoise Caterpie
Metapod Butterfree Weedle Kakuna Beedrill Pidgey Pidgeotto Pidgeot Rattata Raticate
Spearow Fearow Ekans Arbok Pikachu Raichu Sandshrew Sandslash Nidoran♀ Nidorina
Nidoqueen Nidoran♂ Nidorino Nidoking Clefairy Clefable Vulpix Ninetales Jigglypuff Wigglytuff
Zubat Golbat Oddish Gloom Vileplume Paras Parasect Venonat Venomoth Diglett
Dugtrio Meowth Persian Psyduck Golduck Mankey Primeape Growlithe Arcanine Poliwag
Poliwhirl Poliwrath Abra Kadabra Alakazam Machop Machoke Machamp Bellsprout Weepinbell
Victreebel Tentacool Tentacruel Geodude Graveler Golem Ponyta Rapidash Slowpoke Slowbro
Magnemite Magneton Farfetch'd Doduo Dodrio Seel Dewgong Grimer Muk Shellder
Cloyster Gastly Haunter Gengar Onix Drowzee Hypno Krabby Kingler Voltorb
Electrode Exeggcute Exeggutor Cubone Marowak Hitmonlee Hitmonchan Lickitung Koffing Weezing
Rhyhorn Rhydon Chansey Tangela Kangaskhan Horsea Seadra Goldeen Seaking Staryu
Starmie Mr.Mime Scyther Jynx Electabuzz Magmar Pinsir Tauros Magikarp Gyarados
Lapras Ditto Eevee Vaporeon Jolteon Flareon Porygon Omanyte Omastar Kabuto
Kabutops Aerodactyl Snorlax Articuno Zapdos Moltres Dratini Dragonair Dragonite Mewtwo
Mew Chikorita Bayleef Meganium Cyndaquil Quilava Typhlosion Totodile Croconaw Feraligatr
Sentret Furret Hoothoot Noctowl Ledyba Ledian Spinarak Ariados Crobat Chinchou
Lanturn Pichu Cleffa Igglybuff Togepi Togetic Natu Xatu Mareep Flaaffy
Ampharos Bellossom Marill Azumarill Sudowoodo Politoed Hoppip Skiploom Jumpluff Aipom
Sunkern Sunflora Yanma Wooper Quagsire Espeon Umbreon Murkrow Slowking Misdreavus
Unown Wobbuffet Girafarig Pineco Forretress Dunsparce Gligar Steelix Snubbull Granbull
Qwilfish Scizor Shuckle Heracross Sneasel Teddiursa Ursaring Slugma Magcargo Swinub
Piloswine Corsola Remoraid Octillery Delibird Mantine Skarmory Houndour Houndoom Kingdra
Phanpy Donphan Porygon2 Stantler Smeargle Tyrogue Hitmontop Smoochum Elekid Magby
Miltank Blissey Raikou Entei Suicune Larvitar Pupitar Tyranitar Lugia Ho-Oh
Celebi
""".split()

# internal ids 277..411
_HOENN_INTERNAL = """
Treecko Grovyle Sceptile Torchic Combusken Blaziken Mudkip Marshtomp Swampert Poochyena
Mightyena Zigzagoon Linoone Wurmple Silcoon Beautifly Cascoon Dustox Lotad Lombre
Ludicolo Seedot Nuzleaf Shiftry Nincada Ninjask Shedinja Taillow Swellow Shroomish
Breloom Spinda Wingull Pelipper Surskit Masquerain Wailmer Wailord Skitty Delcatty
Kecleon Baltoy Claydol Nosepass Torkoal Sableye Barboach Whiscash Luvdisc Corphish
Crawdaunt Feebas Milotic Carvanha Sharpedo Trapinch Vibrava Flygon Makuhita Hariyama
Electrike Manectric Numel Camerupt Spheal Sealeo Walrein Cacnea Cacturne Snorunt
Glalie Lunatone Solrock Azurill Spoink Grumpig Plusle Minun Mawile Meditite
Medicham Swablu Altaria Wynaut Duskull Dusclops Roselia Slakoth Vigoroth Slaking
Gulpin Swalot Tropius Whismur Loudred Exploud Clamperl Huntail Gorebyss Absol
Shuppet Banette Seviper Zangoose Relicanth Aron Lairon Aggron Castform Volbeat
Illumise Lileep Cradily Anorith Armaldo Ralts Kirlia Gardevoir Bagon Shelgon
Salamence Beldum Metang Metagross Regirock Regice Registeel Kyogre Groudon Rayquaza
Latias Latios Jirachi Deoxys Chimecho
""".split()

assert len(_KANTO_JOHTO) == 251 and len(_HOENN_INTERNAL) == 135


def species_en(sp):
    """English name of an internal species id ('' if unknown)."""
    if sp is None:
        return ""
    if 1 <= sp <= 251:
        return _KANTO_JOHTO[sp - 1].replace("Mr.Mime", "Mr. Mime")
    if 277 <= sp <= 411:
        return _HOENN_INTERNAL[sp - 277]
    return ""


# Region map section names (map header byte 0x14), English, checked one by one
# against the Japanese names in the JP ROMs (2026-12-01).
_TOWNS_RSE = ("Littleroot Town", "Oldale Town", "Dewford Town", "Lavaridge Town", "Fallarbor Town",
              "Verdanturf Town", "Pacifidlog Town", "Petalburg City", "Slateport City", "Mauville City",
              "Rustboro City", "Fortree City", "Lilycove City", "Mossdeep City", "Sootopolis City",
              "Ever Grande City")
MAPSEC_RSE = {i: n for i, n in enumerate(_TOWNS_RSE)}
MAPSEC_RSE.update({0x10 + i: f"Route {101 + i}" for i in range(34)})
MAPSEC_RSE.update({
    0x32: "Underwater", 0x33: "Underwater", 0x34: "Underwater", 0x35: "Underwater", 0x36: "Underwater",
    0x37: "Granite Cave", 0x38: "Mt. Chimney", 0x39: "Safari Zone", 0x3A: "Battle Frontier",
    0x3B: "Petalburg Woods", 0x3C: "Rusturf Tunnel", 0x3D: "Abandoned Ship", 0x3E: "New Mauville",
    0x3F: "Meteor Falls", 0x40: "Meteor Falls", 0x41: "Mt. Pyre", 0x42: "Team Hideout",
    0x43: "Shoal Cave", 0x44: "Seafloor Cavern", 0x45: "Underwater", 0x46: "Victory Road",
    0x47: "Mirage Island", 0x48: "Cave of Origin", 0x49: "Southern Island", 0x4A: "Fiery Path",
    0x4B: "Fiery Path", 0x4C: "Jagged Pass", 0x4D: "Jagged Pass", 0x4E: "Sealed Chamber",
    0x4F: "Underwater", 0x50: "Scorched Slab", 0x51: "Island Cave", 0x52: "Desert Ruins",
    0x53: "Ancient Tomb", 0x54: "Inside of Truck", 0x55: "Sky Pillar", 0x56: "Secret Base",
    0x57: "Special Area",
    # Emerald additions
    0xC5: "Aqua Hideout", 0xC6: "Magma Hideout", 0xC7: "Mirage Tower", 0xC8: "Birth Island",
    0xC9: "Faraway Island", 0xCA: "Artisan Cave", 0xCB: "Marine Cave", 0xCC: "Underwater",
    0xCD: "Terra Cave", 0xCE: "Underwater", 0xCF: "Underwater", 0xD0: "Underwater",
    0xD1: "Desert Underpass", 0xD2: "Altering Cave", 0xD3: "Navel Rock", 0xD4: "Trainer Hill",
})
_TOWNS_FRLG = ("Pallet Town", "Viridian City", "Pewter City", "Cerulean City", "Lavender Town",
               "Vermilion City", "Celadon City", "Fuchsia City", "Cinnabar Island", "Indigo Plateau",
               "Saffron City", "Route 4", "Route 10")
MAPSEC_FRLG = {0x58 + i: n for i, n in enumerate(_TOWNS_FRLG)}
MAPSEC_FRLG.update({0x65 + i: f"Route {1 + i}" for i in range(25)})
MAPSEC_FRLG.update({
    0x7E: "Viridian Forest", 0x7F: "Mt. Moon", 0x80: "S.S. Anne", 0x81: "Underground Path",
    0x82: "Underground Path", 0x83: "Diglett's Cave", 0x84: "Victory Road", 0x85: "Rocket Hideout",
    0x86: "Silph Co.", 0x87: "Pokémon Mansion", 0x88: "Safari Zone", 0x89: "Pokémon League",
    0x8A: "Rock Tunnel", 0x8B: "Seafoam Islands", 0x8C: "Pokémon Tower", 0x8D: "Cerulean Cave",
    0x8E: "Power Plant", 0x8F: "One Island", 0x90: "Two Island", 0x91: "Three Island",
    0x92: "Four Island", 0x93: "Five Island", 0x94: "Seven Island", 0x95: "Six Island",
    0x96: "Kindle Road", 0x97: "Treasure Beach", 0x98: "Cape Brink", 0x99: "Bond Bridge",
    0x9A: "Three Isle Port", 0x9B: "Sevii Isle 6", 0x9C: "Sevii Isle 7", 0x9D: "Sevii Isle 8",
    0x9E: "Sevii Isle 9", 0x9F: "Resort Gorgeous", 0xA0: "Water Labyrinth", 0xA1: "Five Isle Meadow",
    0xA2: "Memorial Pillar", 0xA3: "Outcast Island", 0xA4: "Green Path", 0xA5: "Water Path",
    0xA6: "Ruin Valley", 0xA7: "Trainer Tower", 0xA8: "Canyon Entrance", 0xA9: "Sevault Canyon",
    0xAA: "Tanoby Ruins", 0xAB: "Sevii Isle 22", 0xAC: "Sevii Isle 23", 0xAD: "Sevii Isle 24",
    0xAE: "Navel Rock", 0xAF: "Mt. Ember", 0xB0: "Berry Forest", 0xB1: "Icefall Cave",
    0xB2: "Rocket Warehouse", 0xB3: "Trainer Tower", 0xB4: "Dotted Hole", 0xB5: "Lost Cave",
    0xB6: "Pattern Bush", 0xB7: "Altering Cave", 0xB8: "Tanoby Chambers", 0xB9: "Three Isle Path",
    0xBA: "Tanoby Key", 0xBB: "Birth Island", 0xBC: "Monean Chamber", 0xBD: "Liptoo Chamber",
    0xBE: "Weepth Chamber", 0xBF: "Dilford Chamber", 0xC0: "Scufib Chamber", 0xC1: "Rixy Chamber",
    0xC2: "Viapois Chamber", 0xC3: "Ember Spa", 0xC4: "Celadon Dept.",
})


def mapsec_en(kind, mapsec):
    """English region-map-section name, or None (kind: 'rse' / 'frlg')."""
    return (MAPSEC_FRLG if kind == "frlg" else MAPSEC_RSE).get(mapsec)
