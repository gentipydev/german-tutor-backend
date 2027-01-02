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

_BEFORE = ("vorher./davor./früher./vor_dem/vor_der/vor_samstag/vorm./vor_uns/bevor_ich/bevor_wir/"
           "vor_ich/vor_wir/bis_zum_einzug/bis_zur_übergabe/bis_samstag/diese_woche/noch_leer/"
           "schon_morgen/zuerst_repar/erst_repar/zuerst_das_fenster/erst_das_fenster")
_AFTER = "nachher./danach./später./nach_dem/nach_der"
# "Danach ist mir lieber, weil ich vorher noch in Köln bin."
_RATHER_AFTER = "/".join(f"{when}_{verb}" for when in (
    "nachher", "danach", "später", "nach_dem_einzug", "nach_der_übergabe")
    for verb in ("ist", "wäre", "passt", "geht"))
# What may come before something else: "Rufen Sie mich bitte vorher an."
_ELSE = "bescheid/anruf/ruf/melde/schlüssel/sehen./anschau/besichtig/einzuzieh"
_MAY_I = "-kann_ich/könnte_ich/muss_ich/darf_ich/soll_ich"
# What a lease is about, and what makes a question of it ("Die Kaution?" is none).
_LEASE = ("nebenkosten/kaution/kündig/miete./heizung/strom./wasser./müll/haustier/hund./katze/"
          "keller/garten/garage/küche/schlüssel/übergabe/streichen/hausordnung")
_ASKS = ("was./wie./wann/wo./wer./warum/welche/ob./ist./sind./muss/kann./können_wir/"
         "könnten_wir/darf/gibt/kostet/bedeutet/heißt/gehör/bekomm/brauch")

WAYS: dict[str, tuple[str, ...]] = {
    # Wohnen
    "Ich habe noch eine Frage zu …": (
        "# ich/wir/mir frage./fragen. noch/eine/etwas/zwei/paar/kurz/mal/da."
        " -haben_sie -hast_du -meine./meinen./gute_frage"
        " -später/falls/wenn_ich_noch_fragen/wenn_ich_fragen",
        "# eine_frage noch/zu./zum./zur. -haben_sie -hast_du -später/falls/wenn_ich_noch_eine",
        "# ich wissen/wüsste noch/gern/genau",
        "# mich würde interess",
        "# noch_was/noch_etwas/noch_eins/noch_eine_sache zu./zum./zur./wegen -tun./sagen/erzähl",
        "# eine_sache/ein_satz/einen_satz/eine_stelle/ein_punkt/einen_punkt nicht"
        " klar./sicher./verst",
        "# eine_sache/etwas/noch_was/noch_eins unklar",
        # What isn't clear in it is asked as well.
        f"# {_LEASE}/vertrag/seite/satz/punkt/stelle nicht verst/klar./sicher./genau"
        " -frage./fragen./kein_problem",
        # Most people just ask.
        f"?# {_LEASE} {_ASKS} -wie_bitte -haben_sie_noch/haben_sie_frage"
        " -vorher/früher/vor_der/vor_dem/bevor/repar/handwerker/schreib",
    ),
    "Vorher wäre es mir lieber, weil …": (
        f"# {_BEFORE} lieber/besser/schöner/am_besten/am_liebsten/wichtig/bevorzug/vorzieh"
        f" -egal/lieber_nach/lieber_später/{_RATHER_AFTER}/{_ELSE}",
        f"# {_BEFORE} will_das/möchte_das/möchte_es/hätte_das/hätte_es/brauche_das"
        " -egal/lesen./sehen./anschau/überleg",
        f"?~# {_BEFORE} lieber/besser/schöner/sinnvoll -egal/{_ELSE} {_MAY_I}",
        # "Mit einem kaputten Fenster ziehe ich ungern ein."
        "~# kaputte/kaputtem/kaputtes/offene ziehe./ziehen./einziehen./einziehe."
        " ungern/nicht_ein/nicht_gern/möchte_ich_nicht/will_ich_nicht",
        # "Nein, bitte vorher.": a few words are enough.
        f"~# {_BEFORE} bitte -egal/{_ELSE}/sagen/geben/schick/zeig/*vertrag {_MAY_I}",
        f"# {_BEFORE} repar/handwerker/gemacht./machen/macht./erledigt/fertig/ordnung/kommen/"
        "geht./ginge"
        " könn/kann./möcht/soll/muss./müss/bitte/ginge/geht./hätte/würde/brauch/gern"
        f" -egal/bescheid {_MAY_I}",
        f"?~# {_BEFORE} repar/handwerker/gemacht./machen/erledig/fertig/kommen/geht./ginge"
        f" könn/kann./soll/geht./ginge/bitte/möglich -bescheid {_MAY_I}",
        f"?~# {_BEFORE} es_möglich/das_möglich/auch_möglich/nicht_möglich/samstag_möglich/"
        f"einzug_möglich/übergabe_möglich -{_ELSE} {_MAY_I}",
        "# wenn_ich_einzieh/wenn_wir_einzieh/wenn_ich_komme./wenn_wir_kommen./beim_einzug/"
        "zum_einzug/wenn_ich_den_schlüssel/wenn_wir_den_schlüssel/wenn_ich_die_schlüssel/"
        "wenn_wir_die_schlüssel fertig/repar/ordnung/gemacht./erledigt/zugeh/schließ"
        " wichtig/möcht/soll/muss./müss/will./wollen/gern/lieber/am_liebsten/besser"
        f" -egal {_MAY_I}",
        f"# {_AFTER} schlecht/schwierig/schwer./ungünstig/zu_spät/problem",
        f"# {_AFTER} nicht/nie/niemand/kein/keine/keinen geht./gut./passt/zeit./möglich/hause/da."
        " -vorher_/lieber_nach/besser_nach",
    ),
    "Könnten Sie das in den Vertrag schreiben?": (
        "# *vertrag schreib/aufnehm/notier/notiz/ergänz/hinein/rein./reinschreib/festhalt/eintrag"
        " -was./wo./ich_schreibe",
        "# *vertrag nehm auf. -was./wo.",
        "# *vertrag steh/geschrieben/aufgenommen/notiert/festgehalten"
        " möcht/soll/muss./kann./könnt/hätte/wäre/würde/wichtig/möglich -was./wo.",
        "# im_vertrag/im_mietvertrag haben./sein./möchte_das/will_das/hätte_das"
        " möcht/soll/muss./will./wollen/gern/hätte/lieber/würde",
        "# in_den_vertrag/in_den_mietvertrag/in_vertrag kann./könn/muss./soll/möcht/bitte"
        f" -was./wo./schau/seh/les {_MAY_I}",
        "# schriftlich/auf_papier -schon_schriftlich",
        "?~# schriftlich -schon_schriftlich",
        "~# schwarz_auf_weiß -brauch",
        "# dazuschreib/aufschreib/hinschreib/hineinschreib/reinschreib/notier/ergänz/festhalt/"
        "hinzufüg/dazufüg/einfüg könn/kann./bitte/möcht/würde/sollte/muss."
        " -ich_mir/*nummer/adresse/telefon/namen.",
        "# schreib dazu./auf./hinein./rein./hin./drauf. -ich_schreibe"
        " -nummer/adresse/telefon/mail/namen.",
        "# füg dazu./hinzu./ein. -ich_füge",
        f"# das. muss/müsst/soll/kann./könn rein./hinein. noch/da./fenster {_MAY_I}",
        "# zusatz könn/kann./bitte/möcht/hätte/machen./schreib -was./wo.",
        "# ein_satz/einen_satz/eine_zeile/eine_notiz könn/kann./bitte/möcht/muss./würde"
        " mach/schreib/dazu/rein./ergänz/einfüg -ich_mir/streich",
        "# drinsteh/draufsteh/dabeisteh wenn./sobald/dass./soll/muss./möcht -schon/was./wo.",
    ),
}
