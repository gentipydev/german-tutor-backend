"""By which words the three sentences of a role play are known, for the units after A2: what
the card after the call counts (app/live/unit_result.py).

The rule by which a rehearsal of an own appointment counts (`says` in app/appointments/said.py)
knows the words of an office. That "schriftlich" and "in den Vertrag" ask for the same it can't
know, and it takes "Da muss ich noch meine Frau fragen" for "Ich habe noch eine Frage". So each
sentence has its ways here, as the ready sentences of a rehearsal have theirs. A line is one
way, in the language of app/appointments/heard.py: of each group one word; "-" may not be
there; "?" only when it is asked; "#" any other words are fine; "~" with "nicht" or without.

Every sentence of such a unit is tried out with natural and with wrong ways to say it
(tests/test_unit_ways.py): a new unit brings its own there, and here what they need."""

_BEFORE = "vorher./davor./früher./vor_dem/vor_der/vor_samstag/vorm./bevor_ich"
_AFTER = "nachher./danach./später./nach_dem/nach_der"

WAYS: dict[str, tuple[str, ...]] = {
    # Wohnen
    "Ich habe noch eine Frage zu …": (
        "# ich/wir/mir frage./fragen. noch/eine/etwas/zwei/paar/kurz/mal/da."
        " -haben_sie -hast_du -meine./meinen.",
        "# eine_frage noch/zu./zum./zur. -haben_sie -hast_du",
        "# ich wissen/wüsste noch/gern/genau",
    ),
    "Vorher wäre es mir lieber, weil …": (
        f"# {_BEFORE} lieber/besser/wichtig -egal/lieber_nach/lieber_später",
        f"# {_BEFORE} repar/handwerker/gemacht./machen/macht./fertig/kommen/geht./ginge"
        " könn/kann./möcht/soll/muss./müss/bitte/ginge/geht./hätte/würde/brauch"
        " -egal -kann_ich/könnte_ich/muss_ich/darf_ich/soll_ich",
        f"?~# {_BEFORE} repar/handwerker/gemacht./machen/fertig/kommen/geht./ginge"
        " könn/kann./soll/geht./ginge/bitte -kann_ich/könnte_ich/muss_ich/darf_ich/soll_ich",
        f"# {_AFTER} schlecht/schwierig/schwer./ungünstig/zu_spät/problem",
    ),
    "Könnten Sie das in den Vertrag schreiben?": (
        "# *vertrag schreib/aufnehm/notier/ergänz/hinein/rein./festhalt/eintrag"
        " -was./wo./ich_schreibe",
        "# *vertrag steh/geschrieben/aufgenommen/notiert/festgehalten"
        " möcht/soll/muss./kann./könnt/hätte/wäre/würde -was./wo.",
        "# schriftlich",
        "?~# schriftlich",
        "# dazuschreib/aufschreib/notier/festhalt/hineinschreib/reinschreib"
        " könn/kann./bitte/möcht/würde/sollte -ich_mir",
        "# schreib dazu./auf./hinein./rein. -ich_schreibe",
    ),
}
