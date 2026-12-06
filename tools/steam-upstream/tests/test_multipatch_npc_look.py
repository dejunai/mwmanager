"""Multipatch NPC merge: when race, head and hair merge into a look no plugin has, race wins (Baadargo stays
a Senche-Raht, with a Senche head; Mendel Eves stays a Dark Elf, with a Dark Elf head), and a merged inventory
doesn't carry two wearable items for one slot (two pairs of pants)."""
import struct

from conftest import m, sub, z, rec, plugin, _load

R = _load("mwdialog_records")
MW = [("Morrowind.esm", 0)]


def body_part(id_, race, part, female=False):
    return rec("BODY", sub("NAME", z(id_)) + sub("MODL", z("b\\x.nif")) + sub("FNAM", z(race))
               + sub("BYDT", bytes([part, 0, 1 if female else 0, 0])))


def race(name):
    return rec("RACE", sub("NAME", z(name)) + sub("RADT", b"\0" * 140))


def clot(id_, slot):
    return rec("CLOT", sub("NAME", z(id_)) + sub("MODL", z("c\\x.nif")) + sub("FNAM", z(id_))
               + sub("CTDT", struct.pack("<ifH", slot, 1.0, 5)))


def armo(id_, slot):
    return rec("ARMO", sub("NAME", z(id_)) + sub("MODL", z("a\\x.nif")) + sub("FNAM", z(id_))
               + sub("AODT", struct.pack("<ifiiii", slot, 6.0, 100, 100, 100, 10)))


def npc(race_="Khajiit", head="kh_head", hair="kh_hair", flag=0x18, items=("pants_a",), name="Baadargo"):
    b = (sub("NAME", z(name)) + sub("MODL", z("base_animKnA.nif")) + sub("FNAM", z(name)) + sub("RNAM", z(race_))
         + sub("CNAM", z("Slave")) + sub("ANAM", z("")) + sub("BNAM", z(head)) + sub("KNAM", z(hair))
         + sub("NPDT", struct.pack("<H", 1) + bytes(10)) + sub("FLAG", struct.pack("<I", flag)))
    for it in items:
        b += sub("NPCO", struct.pack("<i", 1) + it.encode().ljust(32, b"\0"))
    return rec("NPC_", b + sub("AIDT", bytes(12)))


WORLD = [race("Khajiit"), race("Senche-Raht"), race("Dark Elf"), race("Nord"),
         body_part("kh_head", "Khajiit", 0), body_part("kh_hair", "Khajiit", 1),
         body_part("kh_head2", "Khajiit", 0), body_part("kh_hair2", "Khajiit", 1),
         body_part("se_head", "Senche-Raht", 0), body_part("se_hair", "Senche-Raht", 1),
         body_part("de_head", "Dark Elf", 0), body_part("de_hair", "Dark Elf", 1),
         body_part("de_hair2", "Dark Elf", 1), body_part("de_head2", "Dark Elf", 0),
         body_part("nord_head", "Nord", 0), body_part("nord_head2", "Nord", 0),
         body_part("nord_hair", "Nord", 1), body_part("nord_hair2", "Nord", 1),
         body_part("kh_fhead", "Khajiit", 0, True), body_part("kh_fhair", "Khajiit", 1, True),
         clot("pants_a", 0), clot("pants_b", 0), clot("pants_c", 0), clot("vest_a", 2), clot("skirt_a", 7),
         clot("ring_a", 8), clot("ring_b", 8), armo("bracer_r", 10), armo("cuirass_a", 1), armo("cuirass_b", 1),
         rec("MISC", sub("NAME", z("junk_a")) + sub("MODL", z("m\\m.nif")) + sub("FNAM", z("j"))
             + sub("MCDT", struct.pack("<fii", 1.0, 1, 0))),
         rec("MISC", sub("NAME", z("junk_b")) + sub("MODL", z("m\\m.nif")) + sub("FNAM", z("j"))
             + sub("MCDT", struct.pack("<fii", 1.0, 1, 0)))]


def merged(tmp_path, versions, extra=()):
    """versions: [(plugin name, NPC_ record)] after Morrowind.esm's (the first is the original). Returns the
    merged NPC_ (the last plugin's own when the merge changes nothing in it) as {field: value}: RNAM, BNAM,
    KNAM as strings, FLAG as an int, NPCO as a list of item ids."""
    order = []
    for i, (name, r) in enumerate(versions):
        path = str(tmp_path / name)
        recs = ([r] + WORLD + list(extra)) if i == 0 else [r]
        plugin(path, [] if i == 0 else MW, recs)
        order.append((name, path))
    got = m.merged_objects(order, only={("NPC_", "baadargo")})[0]
    assert len(got) <= 1
    last = got[0] if got else versions[-1][1]          # no record: the last plugin's own already is the merge
    out, items = {}, []
    for n, d in m.iter_subs(last[16:]):
        n = n.decode() if isinstance(n, bytes) else n
        if n == "NPCO":
            items.append(m.cstr(d[4:]))
        elif n in ("RNAM", "BNAM", "KNAM"):
            out[n] = m.cstr(d)
        elif n == "FLAG":
            out[n] = struct.unpack_from("<I", d)[0]
    out["NPCO_ORDER"] = items
    out["NPCO"] = sorted(items)
    return out


def test_baadargo_senche_race_keeps_the_last_fitting_senche_head(tmp_path):
    """A plugin changes race, head and hair to Senche-Raht; a later one changes head and hair for the
    original Khajiit race, measured against Morrowind, so it does not undo the race. Merged one by one:
    Senche-Raht with a Khajiit head. Race wins: Senche-Raht stays, with that plugin's head and hair."""
    got = merged(tmp_path, [("Morrowind.esm", npc()),
                            ("Senche.esp", npc("Senche-Raht", "se_head", "se_hair")),
                            ("Luce.esp", npc("Khajiit", "kh_head2", "kh_hair2"))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Senche-Raht", "se_head", "se_hair")


def test_the_group_comes_from_whoever_changed_it_last(tmp_path):
    got = merged(tmp_path, [("Morrowind.esm", npc()),
                            ("Luce.esp", npc("Khajiit", "kh_head2", "kh_hair2")),
                            ("Senche.esp", npc("Senche-Raht", "se_head", "se_hair"))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Senche-Raht", "se_head", "se_hair")


def test_a_coherent_mix_of_two_plugins_is_kept(tmp_path):
    """One plugin gives a new hair, another a new head, both fit the race: nothing is broken, so the merge
    keeps both changes."""
    got = merged(tmp_path, [("Morrowind.esm", npc("Dark Elf", "de_head", "de_hair")),
                            ("Hair.esp", npc("Dark Elf", "de_head", "de_hair2")),
                            ("Head.esp", npc("Dark Elf", "de_head2", "de_hair"))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Dark Elf", "de_head2", "de_hair2")


def test_an_intentional_cross_race_head_from_one_plugin_is_preserved(tmp_path):
    """A mod that sets a Nord head on a Dark Elf on purpose: that look exists in one plugin, so it stays even
    though the head doesn't fit the race, also when another plugin changes something else."""
    got = merged(tmp_path, [("Morrowind.esm", npc("Dark Elf", "de_head", "de_hair")),
                            ("Odd.esp", npc("Dark Elf", "nord_head", "de_hair")),
                            ("Other.esp", npc("Dark Elf", "de_head", "de_hair", items=("pants_a", "vest_a")))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Dark Elf", "nord_head", "de_hair")


def test_a_look_nobody_has_keeps_the_winning_race_and_a_fitting_head(tmp_path):
    """Mendel Eves-shaped: a race fix in one plugin and a Nord head and hair in another, made against the
    original. A Dark Elf with a Nord head exists nowhere. The Dark Elf race stays, with the race plugin's
    Dark Elf head and hair, not the later Nord head."""
    got = merged(tmp_path, [("Morrowind.esm", npc("Nord", "nord_head", "nord_hair")),
                            ("Purists.esp", npc("Dark Elf", "de_head", "de_hair")),
                            ("Faces.esp", npc("Nord", "nord_head2", "nord_hair2"))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Dark Elf", "de_head", "de_hair")


def test_fitting_head_comes_from_the_last_plugin_that_fits_the_winning_race(tmp_path):
    """Two plugins set a Dark Elf race and matching head; a later one sets a Nord head against the original.
    The later Dark Elf plugin's head and hair are used, not the first race fix and not the Nord head."""
    got = merged(tmp_path, [("Morrowind.esm", npc("Nord", "nord_head", "nord_hair")),
                            ("Purists.esp", npc("Dark Elf", "de_head", "de_hair")),
                            ("NOD.esp", npc("Dark Elf", "de_head2", "de_hair2")),
                            ("Faces.esp", npc("Nord", "nord_head2", "nord_hair2"))])
    assert (got["RNAM"], got["BNAM"], got["KNAM"]) == ("Dark Elf", "de_head2", "de_hair2")


def test_the_female_flag_stays_with_a_fitting_womans_head(tmp_path):
    """A plugin makes the NPC a woman with a woman's head; a later one swaps in a man's head, measured against
    the original, so it does not undo the female flag. Merged one by one: a female flag with a man's head.
    The female flag stays, with the woman's head and hair, and the other flag bits are untouched."""
    got = merged(tmp_path, [("Morrowind.esm", npc("Khajiit", "kh_head", "kh_hair", flag=0x18)),
                            ("Her.esp", npc("Khajiit", "kh_fhead", "kh_fhair", flag=0x19)),
                            ("Him.esp", npc("Khajiit", "kh_head2", "kh_hair2", flag=0x18))])
    assert got["BNAM"] == "kh_fhead" and got["FLAG"] & 1 == 1 and got["FLAG"] & 0x18 == 0x18


def test_two_pants_from_different_plugins_become_the_later_ones(tmp_path):
    """Baadargo: one plugin swaps the pants and adds a vest, a later one swaps the pants again."""
    got = merged(tmp_path, [("Morrowind.esm", npc(items=("pants_a", "bracer_r"))),
                            ("Vest.esp", npc(items=("pants_b", "vest_a", "bracer_r"))),
                            ("Pants.esp", npc(items=("pants_c", "bracer_r")))])
    assert got["NPCO"] == ["bracer_r", "pants_c", "vest_a"]


def test_two_items_one_plugin_lists_together_are_kept(tmp_path):
    """Two outfits on purpose: both pants in a single plugin's NPC_ stay (another plugin changing something
    unrelated doesn't make them a merge artifact)."""
    got = merged(tmp_path, [("Morrowind.esm", npc(items=("pants_a",))),
                            ("Outfits.esp", npc(items=("pants_a", "pants_b"))),
                            ("Name.esp", npc(items=("pants_a",), flag=0x19))])
    assert got["NPCO"] == ["pants_a", "pants_b"]


def test_rings_unwearable_and_unknown_items_are_never_dropped(tmp_path):
    got = merged(tmp_path, [("Morrowind.esm", npc(items=("bracer_r",))),
                            ("One.esp", npc(items=("bracer_r", "ring_a", "junk_a", "mystery"))),
                            ("Two.esp", npc(items=("bracer_r", "ring_b", "junk_b")))])
    assert got["NPCO"] == ["bracer_r", "junk_a", "junk_b", "mystery", "ring_a", "ring_b"]


def test_armor_slots_dedupe_the_same_way(tmp_path):
    got = merged(tmp_path, [("Morrowind.esm", npc(items=("bracer_r",))),
                            ("A.esp", npc(items=("bracer_r", "cuirass_a"))),
                            ("B.esp", npc(items=("bracer_r", "cuirass_b", "skirt_a")))])
    assert got["NPCO"] == ["bracer_r", "cuirass_b", "skirt_a"]


def test_dedupe_equipment_unit():
    slot = {"pants_a": "pants", "pants_b": "pants", "vest_a": "shirt"}.get
    inv = {("pants_a", 1): b"a", ("pants_b", 1): b"b", ("vest_a", 1): b"v", ("mystery", 1): b"m"}
    origin = {("pants_a", 1): 1, ("pants_b", 1): 2, ("vest_a", 1): 1}
    out = R.dedupe_equipment(inv, origin, [{"pants_a", "vest_a"}, {"pants_b"}], slot)
    assert set(out) == {("pants_b", 1), ("vest_a", 1), ("mystery", 1)}
    out = R.dedupe_equipment(inv, origin, [{"pants_a", "pants_b", "vest_a"}], slot)      # one plugin lists both
    assert set(out) == set(inv)


def test_equip_slot_reads_clothing_and_armor_types_and_skips_rings():
    assert R.equip_slot("CLOT", rec("CLOT", sub("CTDT", struct.pack("<ifH", 0, 1.0, 5)))[16:]) == "pants"
    assert R.equip_slot("CLOT", rec("CLOT", sub("CTDT", struct.pack("<ifH", 8, 1.0, 5)))[16:]) is None
    bracer = rec("ARMO", sub("AODT", struct.pack("<ifiiii", 10, 6.0, 1, 1, 1, 1)))
    assert R.equip_slot("ARMO", bracer[16:]) == "right bracer"
    assert R.equip_slot("MISC", b"") is None


def test_merged_inventory_order_is_the_same_every_run(tmp_path):
    """New entries go in sorted, not in set order, so the Multipatch is the same bytes on every run."""
    items = ("bracer_r", "ring_b", "ring_a", "junk_b", "junk_a", "mystery", "zeta", "alpha")
    got = merged(tmp_path, [("Morrowind.esm", npc(items=("bracer_r",))),
                            ("One.esp", npc(items=items)),
                            ("Two.esp", npc(items=("bracer_r", "ring_a")))])
    assert got["NPCO"] == sorted(items)
