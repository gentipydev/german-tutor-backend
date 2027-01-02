"""After a role play of B1 the card shows which of its three things the learner got across.
Whoever speaks at that level rarely says a sentence as it stands in the unit: each is tried
out here with natural ways to say it, and with sentences that are about the same thing and
don't say it. A new unit after A2 brings its own."""

import pytest

from app.core.course import BEGINNERS
from app.grammar.drafts import units
from app.live.unit_result import got_across
from app.live.unit_ways import WAYS
from app.topics.content import topics as authored

TRIED = {
    "Ich habe noch eine Frage zu …": {
        "right": [
            "Ich habe noch eine Frage zu den Nebenkosten.",
            "Ich hätte noch eine Frage zur Kaution.",
            "Das klingt gut, aber ich hätte da noch ein paar Fragen.",
            "Dann habe ich noch eine Frage: Was ist bei den Nebenkosten dabei?",
            "Ich habe da noch zwei Fragen zum Vertrag.",
            "Darf ich Sie noch etwas zu den Nebenkosten fragen?",
            "Kann ich noch etwas fragen? Es geht um die Kündigung.",
            "Kann ich kurz etwas fragen?",
            "Eine Frage noch zur Kaution.",
            "Ich wollte noch etwas zur Kaution fragen.",
            "Ich wüsste gern noch, was in den Nebenkosten ist.",
            "Ich möchte noch wissen, wie das mit der Kündigung ist.",
            # Somebody who rents:
            "Ich hätte da noch eine Frage wegen der Kaution.",
            "Was ich noch fragen wollte: Ist der Strom in den Nebenkosten auch mit drin?",
            "Bevor ich unterschreibe, muss ich noch etwas wissen über die Kündigung.",
            "Moment, hier auf Seite vier ist mir eine Sache noch nicht klar.",
            "Ich habe gestern mit meiner Frau alles gelesen, und bei der Heizung war ein Satz, "
            "den wir beide nicht verstanden haben. Können wir da noch mal kurz draufschauen?",
            "Und dann noch was zu den Haustieren: Wir haben eine Katze, ist das okay?",
            "Darf ich kurz noch was fragen? Es geht um den Keller.",
            "Ich habe noch paar Fragen für die Nebenkosten.",
            "Und wie ist das eigentlich mit dem Streichen, muss ich das machen, wenn ich ausziehe?",
            "Bei der Kündigung bin ich nicht sicher, ob ich das richtig verstehe. Drei Monate, "
            "aber ab wann?",
            "Äh, noch eine Frage, was bedeutet das hier, Vorauszahlung?",
            "Mich würde noch interessieren, ob die Miete jedes Jahr höher wird.",
            # Learners, with their mistakes:
            "Ich habe noch eine Frage zu die Nebenkosten.",
            "Entschuldigung, ich habe noch ein Frage für die Kaution.",
            "Ich möchte noch etwas fragen über die Kündigung.",
            "Kann ich noch eine Frage stellen wegen Mietvertrag?",
            "Ich hab noch Frage, es geht über die Nebenkosten.",
            "Noch eine Frage bitte, was ist mit die Kaution?",
            "Eine Frage hätte ich noch zur Kaution.",
            "Ich wollte noch kurz was zu den Nebenkosten fragen.",
            "Bei der Kündigungsfrist ist mir noch was unklar, darf ich da kurz nachfragen?",
            "Bevor ich unterschreibe, müsste ich noch was zur Übergabe wissen.",
            # Somebody who gets stuck:
            "Was ist denn alles in den Nebenkosten?",
            "Wie hoch ist die Kaution?",
            "Darf ich eine Katze haben?",
            "Den Satz auf Seite vier verstehe ich nicht.",
            "Was bedeutet Kaution?",
            "Frage noch: die Kaution, wann muss ich bezahlen?",
            "Muss ich die Kaution sofort bezahlen?",
            "Ich habe eine Frage, bitte. Nebenkosten, was ist das?",
            # A teacher, as their learners say it and as people do:
            "Ich habe noch eine Frage über die Nebenkosten.",
            "Ich hab noch ein Frage zu die Kaution.",
            "Ich habe noch Frage zum Mietvertrag.",
            "Ich möchte noch etwas fragen wegen der Kündigungsfrist.",
            "Ich wollte noch fragen, wie hoch ist die Kaution.",
            "Noch eine Frage, bitte: Was ist mit den Nebenkosten?",
            "Zu den Nebenkosten hätte ich noch eine Frage.",
            "Was ich noch fragen wollte: Wie läuft das mit der Kaution?",
            "Bei der Kündigungsfrist ist mir noch was unklar. Darf ich da kurz nachfragen?",
            "Eins noch: Was ist bei den Nebenkosten eigentlich alles dabei?",
            # Somebody else who rents:
            "Eine Frage hätte ich noch, und zwar zur Kaution.",
            "Was ich noch fragen wollte: Ist die Heizung in den Nebenkosten schon drin?",
            "Entschuldigung, ich habe noch ein Frage über die Nebenkosten.",
            "Moment, hier bei der Kündigungsfrist verstehe ich etwas nicht. Können Sie mir das "
            "erklären?",
            "Darf ich noch kurz was fragen? Es geht um den Strom.",
            "Wie ist das eigentlich mit der Kaution? Muss ich die auf einmal bezahlen?",
            "Bevor ich unterschreibe, möchte ich noch etwas wissen wegen dem Vertrag.",
            "Zu den Nebenkosten noch mal ganz kurz: Kommt da am Ende vom Jahr noch was dazu?",
            "Ich bin noch nicht ganz sicher bei die Seite vier, da wollte ich Sie fragen.",
            "Eine Sache ist mir noch nicht klar, nämlich wer das Treppenhaus putzt.",
            "Ich hab mir zu Hause was aufgeschrieben, das wollte ich Sie noch fragen: Bleibt die "
            "Küche in der Wohnung?",
            "Und dann noch eine Frage für die Garage, gehört die auch zum Vertrag?",
            # A third one:
            "Können wir noch mal kurz über die Kaution reden? Ich weiß nicht, ob ich die auf "
            "einmal zahlen muss.",
        ],
        "wrong": [
            "Ich habe keine Fragen mehr.",
            "Nein, ich habe keine Frage.",
            "Haben Sie noch Fragen?",
            "Haben Sie vielleicht noch eine Frage an mich?",
            "Das Fenster ist kaputt.",
            "Ich möchte unterschreiben.",
            "Da muss ich noch meine Frau fragen.",
            "Das ist kein Problem.",
            # Somebody who rents:
            "Nein danke, für mich ist alles klar, ich habe keine Fragen mehr zum Vertrag.",
            "Die Nebenkosten sind ganz schön hoch.",
            "Haben Sie noch Fragen zu meinen Unterlagen?",
            "Das mit der Kaution hat mir Ihre Kollegin gestern am Telefon schon erklärt.",
            "Wenn ich später noch eine Frage zur Heizung habe, rufe ich Sie einfach an.",
            "Die Kaution überweise ich am Montag, das Geld ist schon da.",
            "Für meine alte Wohnung habe ich letzte Woche die Kündigung geschrieben.",
            "Auf Seite vier steht, dass ich drei Monate vorher kündigen muss.",
            # Learners:
            "Ich habe keine Fragen mehr zu den Nebenkosten.",
            "Haben Sie noch eine Frage zur Kaution?",
            "Die Nebenkosten sind mir ein bisschen zu hoch.",
            "Meine Frage zur Kündigung hat Ihre Kollegin gestern schon beantwortet.",
            "Ich habe den Vertrag gelesen und alles ist klar für mich.",
            "Die Kaution überweise ich gleich morgen.",
            # Somebody who gets stuck:
            "Die Kaution?",
            "Wie bitte? Die Kaution?",
            "Das verstehe ich nicht.",
            "Ich verstehe Sie nicht, bitte langsamer.",
            "Haben Sie Fragen zu den Nebenkosten?",
            "Die Nebenkosten, ja.",
            "Ich habe die Kaution schon bezahlt.",
            "Gut, die Kaution ist kein Problem.",
            "Ja, das mit der Kündigung ist klar.",
            "Wo kann ich unterschreiben?",
            "Ist das Fenster noch kaputt?",
            "Was haben Sie gesagt?",
            "Können Sie das wiederholen?",
            # A teacher, as their learners say it and as people do:
            "Nein danke, zum Vertrag habe ich keine Fragen mehr.",
            "Haben Sie noch Fragen zu den Nebenkosten?",
            "Die Frage zur Kaution hat mir Ihre Kollegin schon beantwortet.",
            "Die Kündigungsfrist habe ich schon gelesen, das ist alles klar.",
            "Die Kaution überweise ich Ihnen morgen.",
            "Ich habe noch ein Problem mit dem Fenster im Bad.",
            # Somebody else who rents:
            "Nein danke, ich habe keine Fragen mehr, der Vertrag ist für mich in Ordnung.",
            "Die Nebenkosten sind ganz schön hoch, finde ich.",
            "Wenn ich später eine Frage zum Vertrag habe, rufe ich Sie an.",
            "Die Kaution habe ich gestern schon überwiesen.",
            "Den Vertrag habe ich mit meiner Frau gelesen, und wir haben alles verstanden.",
            "Die Frage mit dem Strom haben Sie mir ja am Telefon schon beantwortet, danke.",
            "Die Kündigungsfrist steht auf Seite vier, das habe ich gesehen.",
            # Nothing is asked:
            "Das ist eine gute Frage, das muss ich erst zu Hause besprechen.",
            "Dann melde ich den Strom selbst an.",
            "Das ist sicher kein Problem mit der Kaution.",
        ],
    },
    "Vorher wäre es mir lieber, weil …": {
        "right": [
            "Vorher wäre es mir lieber, weil ich tagsüber arbeite.",
            "Mir wäre es lieber, wenn das vorher gemacht wird.",
            "Es wäre mir lieber, wenn Sie das vor dem Einzug reparieren.",
            "Ich hätte es lieber vorher, weil ich nachher keine Zeit habe.",
            "Mir wäre vorher lieber, denn tagsüber ist niemand da.",
            "Lieber vorher, weil ich den ganzen Tag arbeite.",
            "Vor dem Einzug wäre es besser für mich, weil ich tagsüber nicht da bin.",
            "Könnten Sie es bitte vorher reparieren? Ich bin tagsüber bei der Arbeit.",
            "Können Sie das Fenster vielleicht vor Samstag reparieren?",
            "Ich möchte aber, dass das Fenster vorher repariert wird.",
            "Das Fenster muss repariert sein, bevor ich einziehe.",
            "Geht das nicht vorher?",
            "Kann der Handwerker nicht früher kommen? Ich arbeite tagsüber.",
            "Nachher ist schlecht für mich, weil ich tagsüber arbeite.",
            "Nach dem Einzug ist schwierig, da bin ich nie zu Hause.",
            # Somebody who rents:
            "Mir wäre es lieber, wenn das vor dem Einzug gemacht wird. Ich arbeite nämlich den "
            "ganzen Tag.",
            "Können Sie das nicht vorher machen lassen? Wenn ich da erst mal wohne, ist "
            "tagsüber keiner da, der aufmacht.",
            "Ehrlich gesagt hätte ich das gern fertig, bevor wir einziehen. Wir haben ein Baby, "
            "und im Bad wird es sonst zu kalt.",
            "Nachher ist schlecht für mich, besser vorher, weil ich muss jeden Tag um sechs zur "
            "Arbeit.",
            "Geht das nicht noch diese Woche? Am Samstag kommen schon meine Möbel, und dann "
            "steht alles voll.",
            "Lieber zuerst reparieren und dann ziehe ich ein, sonst regnet es mir ins Bad.",
            "Ich würde bevorzugen vor der Übergabe, weil ich bin neu in meiner Firma und kriege "
            "jetzt keinen Urlaub.",
            "Machen Sie es doch bitte, solange die Wohnung noch leer ist, dann muss ich dafür "
            "nicht extra freinehmen.",
            "Das ist ja Erdgeschoss, da habe ich Angst, wenn das Fenster nicht zugeht. Bitte "
            "lassen Sie es vor Samstag machen.",
            "Kann der Handwerker vielleicht am Freitag kommen, also noch vor uns? Ab Montag bin "
            "ich zwei Wochen auf Montage.",
            "Für mich ist wichtig, dass das Fenster schon in Ordnung ist, wenn ich einziehe, "
            "weil meine Tochter hat Asthma und ein feuchtes Bad ist schlecht für sie.",
            "Vor dem Einzug wäre besser, denn ich habe Nachtschicht und schlafe am Tag.",
            # Learners, with their mistakes:
            "Vorher ist mir lieber, weil ich muss den ganzen Tag arbeiten.",
            "Ich möchte lieber vorher, weil am Tag ist niemand zu Hause.",
            "Es ist besser vor dem Einzug, weil wir haben ein kleines Baby.",
            "Können Sie das bitte vorher machen, weil danach ich habe keine Zeit?",
            "Ich bevorzuge vorher, weil tagsüber ich bin bei der Arbeit.",
            "Für mich ist es besser, wenn der Handwerker kommt vor dem Umzug, weil dann ist die "
            "Wohnung noch leer.",
            "Mir wär's ehrlich gesagt lieber, wenn das noch vor dem Einzug gemacht wird, ich "
            "bin nämlich tagsüber nicht da.",
            "Ginge das auch vor der Übergabe? Danach ist bei mir tagsüber nämlich keiner zu Hause.",
            "Ich fände es besser, wenn das vorher erledigt wird, sonst muss ich mir extra "
            "freinehmen.",
            "Vor Samstag wäre mir schon lieber, weil es sonst im Bad die ganze Zeit zieht.",
            # Somebody who gets stuck:
            "Nein, bitte vorher.",
            "Vorher bitte, ich arbeite.",
            "Ich will das vorher.",
            "Nach dem Einzug habe ich keine Zeit, ich arbeite jeden Tag.",
            "Besser vorher.",
            "Nein, nicht nachher, vorher bitte!",
            "Kann er nicht schon morgen kommen?",
            "Das Fenster bitte vor dem Einzug.",
            # A teacher, as their learners say it and as people do:
            "Vorher ist besser für mich, weil ich arbeite den ganzen Tag.",
            "Ich möchte lieber vorher, weil wir haben ein Baby.",
            "Bitte reparieren Sie das, vor ich einziehe, weil am Tag ist niemand zu Hause.",
            "Es wäre mir lieber vor dem Einzug, weil danach habe ich keine Zeit.",
            "Für mich ist lieber vorher, weil mein Sohn ist noch klein und das Bad ist kalt.",
            "Können Sie das nicht früher machen, also vor dem Einzug? Ich bin nämlich tagsüber "
            "nie da.",
            "Mir wäre es lieber, wenn das noch vor dem Einzug gemacht wird, weil ich mir danach "
            "nicht freinehmen kann.",
            "Ehrlich gesagt hätte ich das gern erledigt, bevor ich einziehe. Tagsüber ist bei uns "
            "keiner da.",
            "Ginge das nicht auch schon vorher? Ich hab ein kleines Kind, und es zieht da ganz "
            "schön rein.",
            "Also, vorher wär mir deutlich lieber, sonst muss ich extra Urlaub nehmen.",
            # Somebody else who rents:
            "Geht das nicht früher? Ich arbeite den ganzen Tag, da kann ich keinen Handwerker "
            "reinlassen.",
            "Mir wäre lieber, Sie machen das noch diese Woche. Danach stehen überall meine "
            "Kartons.",
            "Ich möchte lieber vor dem Einzug, weil ich habe ein Baby und es ist kalt im Bad.",
            "Am besten gleich, solange die Wohnung noch leer ist.",
            "Können Sie das bitte reparieren, bevor wir einziehen? Die Wohnung ist im "
            "Erdgeschoss, da habe ich sonst Angst vor Einbrechern.",
            "Hm, das passt mir nicht so gut. Wenn ich schon da wohne, muss ich für den Handwerker "
            "extra Urlaub nehmen. Davor wäre besser.",
            "Vorher ist besser für mich, ab Montag ich habe neue Arbeit und bin nie zu Hause.",
            "Ich fände es schöner, wenn das bis zur Übergabe fertig ist, mit zwei kleinen Kindern "
            "will ich keine Baustelle im Bad.",
            "Nein, bitte nicht erst danach, sonst zieht es die ganze Zeit, und ich bezahle die "
            "Heizung.",
            "Wäre es auch vor Samstag möglich? Ich habe nämlich Nachtschicht und schlafe am Tag.",
            "Das Fenster muss eigentlich schon zugehen, wenn ich komme, denn im Winter kann man "
            "so nicht duschen.",
            "Ich will das lieber fertig haben vor dem Umzug, nachher habe ich keine Zeit mehr für "
            "Termine.",
            # After "Das wird schwierig …":
            "Wäre es möglich, dass Sie das vorher reparieren?",
            "Ist das auch vor dem Einzug möglich?",
            "Am liebsten vor dem Einzug, weil ich ein Baby habe.",
            # A third one who rents:
            "Ist es nicht besser, wenn die Wohnung noch leer ist? Nachher sind meine Möbel da, "
            "und er hat keinen Platz.",
            "Mit einem kaputten Fenster ziehe ich ungern ein. Das ist Erdgeschoss, da kommt ja "
            "jeder rein.",
            "Am liebsten hätte ich das fertig, wenn wir den Schlüssel kriegen, danach haben wir "
            "mit den Kisten und den Kindern genug zu tun.",
        ],
        "wrong": [
            "Nachher ist es mir lieber.",
            "Vorher oder nachher, das ist mir egal.",
            "Ja, nach dem Einzug ist in Ordnung.",
            "Lieber nachher, vorher habe ich keine Zeit.",
            "Ich trinke lieber Tee.",
            "Vorher war das Fenster nicht kaputt.",
            "War das Fenster vorher auch schon kaputt?",
            "Ich möchte lieber eine andere Wohnung.",
            "Kann ich vorher noch die Küche sehen?",
            "Muss ich die Kaution vorher bezahlen?",
            "Können Sie das Fenster reparieren?",
            "Ich arbeite tagsüber.",
            # Somebody who rents:
            "Kein Problem, das können Sie ruhig machen, wenn ich schon drin wohne.",
            "Nach dem Einzug passt es mir sogar besser, weil ich dann Urlaub habe.",
            "Sagen Sie mir bitte vorher Bescheid, wann der Handwerker kommt, weil ich mir dann "
            "freinehmen muss.",
            "Vorher habe ich in einer WG gewohnt, da war im Bad auch immer etwas kaputt.",
            "Das Fenster geht nicht richtig zu, weil der Griff kaputt ist.",
            "Wann kommt der Handwerker denn genau?",
            "Tagsüber ist bei mir leider niemand zu Hause.",
            "Mir ist egal, wann Sie das machen, Hauptsache, es wird gemacht.",
            # Learners:
            "Nach dem Einzug passt es mir besser, weil ich dann Urlaub habe.",
            "Es ist mir egal, wann der Handwerker kommt, bei uns ist immer jemand zu Hause.",
            "Das Fenster geht nicht zu, weil der Griff ist kaputt.",
            "Vorher habe ich in Köln gewohnt, weil ich dort gearbeitet habe.",
            "Die Wände streiche ich lieber selbst, weil das billiger ist.",
            "Kein Problem, er kann auch nach der Übergabe kommen.",
            # Somebody who gets stuck:
            "Nachher ist besser, vorher habe ich keine Zeit.",
            "Nach dem Einzug ist gut.",
            "Wann kommt er?",
            "Ja, das ist gut, danke.",
            "Ich ziehe erst ein, dann reparieren Sie das Fenster.",
            "Diese Woche habe ich viel Arbeit.",
            "Ich komme vor dem Einzug noch einmal vorbei.",
            "Kann ich vor Samstag den Schlüssel bekommen?",
            "Später ist kein Problem.",
            "Danach ist auch gut.",
            "Ich bin tagsüber nicht zu Hause.",
            # A teacher, as their learners say it and as people do:
            "Nachher ist es mir lieber, weil ich dann selbst dabei sein kann.",
            "Kein Problem, dann kommt der Handwerker eben, wenn ich eingezogen bin.",
            "Abends wäre es mir lieber, weil ich tagsüber arbeite.",
            "Vorher möchte ich noch den Vertrag lesen, weil ich nicht alles verstanden habe.",
            "Das Fenster muss repariert werden, weil es nicht richtig schließt.",
            "Kommt der Handwerker vorher oder erst nach der Übergabe?",
            # Somebody else who rents:
            "Kein Problem, der Handwerker kann gern kommen, wenn ich schon eingezogen bin.",
            "Danach ist mir sogar lieber, weil ich vorher noch in Köln bin.",
            "Vorher habe ich in einer WG gewohnt, weil das billiger war.",
            "Das Fenster war schon bei der Besichtigung kaputt.",
            "Wer bezahlt das eigentlich, Sie oder ich?",
            "Ich ziehe lieber erst am Ersten ein, weil ich meine alte Wohnung noch so lange habe.",
            "Sagen Sie mir bitte vorher Bescheid, weil ich sonst nicht da bin.",
            "Das kleine Fenster kann ich auch selbst reparieren, das ist keine große Sache.",
            # "vorher", but of something else:
            "Mir ist wichtig, dass er mich vorher anruft.",
            "Am besten rufen Sie mich vorher an.",
            "Kann er sich bitte vorher melden?",
            "Nach dem Einzug ist es mir lieber, weil ich vorher noch arbeite.",
            "Ich möchte die Wohnung vorher gern noch einmal sehen.",
            "Ist es möglich, vor Samstag einzuziehen?",
            "Gut, das geht auch.",
        ],
    },
    "Könnten Sie das in den Vertrag schreiben?": {
        "right": [
            "Könnten Sie das in den Vertrag schreiben?",
            "Können Sie das bitte in den Mietvertrag schreiben?",
            "Schreiben Sie das bitte in den Vertrag.",
            "Ich möchte, dass das im Vertrag steht.",
            "Kann das im Vertrag stehen?",
            "Das muss aber im Vertrag stehen.",
            "Kann das in den Vertrag geschrieben werden?",
            "Können wir das schriftlich festhalten?",
            "Könnten wir das schriftlich machen?",
            "Geht das nicht auch schriftlich?",
            "Ich hätte das gern schriftlich.",
            "Könnten Sie mir das schriftlich geben?",
            "Mir wäre es lieber, wenn wir das schriftlich haben.",
            "Können wir das in den Mietvertrag aufnehmen?",
            "Könnten Sie das noch dazuschreiben?",
            "Schreiben Sie es bitte noch dazu?",
            "Bitte notieren Sie das im Vertrag.",
            "Können Sie das bitte aufschreiben?",
            # Somebody who rents:
            "Können wir das bitte noch in den Vertrag reinschreiben?",
            "Mir wäre wohler, wenn das auch im Vertrag steht.",
            "Kann ich das schriftlich haben, am besten gleich hier im Vertrag?",
            "Ist da unten noch Platz? Dann schreiben Sie doch kurz hin, dass das Fenster "
            "repariert wird.",
            "Ich hätte das gern schwarz auf weiß und nicht nur mündlich.",
            "Machen Sie bitte eine kleine Notiz in Vertrag wegen dem Fenster.",
            "Ich unterschreibe gern, aber das mit dem Fenster muss da noch rein.",
            "Nehmen Sie das bitte noch in den Vertrag auf, am besten mit Datum.",
            "Kann man das noch ergänzen, hier hinten, wo steht Sonstiges?",
            "Es wäre nett, wenn Sie das im Vertrag notieren, sonst vergessen wir es beide.",
            "Ich sehe das Fenster hier im Vertrag gar nicht. Fügen Sie das bitte noch dazu?",
            "Meine Freundin hat gesagt, ich soll alles im Vertrag haben, was wir besprechen. "
            "Also bitte auch das mit dem Fenster.",
            # Learners, with their mistakes:
            "Können Sie das bitte in Vertrag schreiben?",
            "Könnten Sie das im Vertrag schreiben, bitte?",
            "Ich möchte, dass Sie schreiben das in den Vertrag.",
            "Kannst du das auch in den Mietvertrag schreiben?",
            "Können Sie das aufschreiben im Vertrag, dann vergessen wir nicht.",
            "Ist es möglich, dass das steht auch im Vertrag?",
            "Können wir das bitte noch in den Vertrag reinschreiben?",
            "Mir wäre wichtig, dass das mit dem Fenster auch im Vertrag steht.",
            "Das hätte ich gern schriftlich, am besten direkt im Mietvertrag.",
            "Könnte man das noch als Zusatz in den Vertrag aufnehmen?",
            # Somebody who gets stuck:
            "Bitte in Vertrag schreiben.",
            "Schreiben Sie das, bitte, in den Vertrag?",
            "Bitte schriftlich.",
            "Kann das in den Vertrag?",
            "Ich möchte das im Vertrag.",
            "Das soll im Vertrag sein.",
            "Können Sie schreiben? In Vertrag?",
            "Ich will das auf Papier.",
            # A teacher, as their learners say it and as people do:
            "Können Sie das bitte in der Vertrag schreiben?",
            "Können Sie das im Vertrag schreiben, mit Datum?",
            "Ist es möglich, dass Sie schreiben das in den Vertrag?",
            "Ich möchte, dass das steht im Vertrag.",
            "Bitte schreiben Sie das auch in Mietvertrag, dann ist sicher.",
            "Könnten Sie mir das bitte schriftlich geben?",
            "Könnten Sie das noch in den Vertrag aufnehmen?",
            "Das hätte ich gern so im Vertrag stehen.",
            "Dann schreiben wir das am besten gleich in den Vertrag rein, oder?",
            "Würden Sie das im Vertrag noch ergänzen? Dann haben wir es beide schwarz auf weiß.",
            # Somebody else who rents:
            "Schreiben Sie das bitte noch mit rein? Also hier in den Vertrag.",
            "Kann das bitte mit in den Mietvertrag?",
            "Ich hätte das gern schriftlich, am besten gleich hier im Vertrag.",
            "Das steht hier aber nicht. Können wir das noch dazuschreiben?",
            "Dann nehmen wir das bitte so in den Vertrag auf, ja?",
            "Ist es möglich, Sie schreiben das in Vertrag? Ich will nur sicher sein.",
            "Mir wäre wohler, wenn das mit dem Fenster auch im Vertrag steht.",
            "Können Sie unten einen Satz machen, dass Sie das Fenster reparieren bis Ende Monat?",
            "Machen wir das doch schwarz auf weiß, hier über der Unterschrift ist noch Platz.",
            "Ich unterschreibe gern, aber erst, wenn das mit dem Fenster da drinsteht.",
            "Bitte können Sie das notieren in der Vertrag, mit Datum und Unterschrift?",
            # A third one:
            "Ich unterschreibe sofort, sobald das mit dem Fenster da drinsteht.",
            "Ist es möglich, dass wir machen einen Zusatz im Vertrag? Dann ist für alle klar.",
            "Und wo steht das jetzt? Im Vertrag finde ich nichts davon, das müsste da noch rein.",
        ],
        "wrong": [
            "Wo steht das im Vertrag?",
            "Was steht im Vertrag?",
            "Das steht schon im Vertrag.",
            "Ich unterschreibe den Vertrag.",
            "Wann kann ich den Vertrag unterschreiben?",
            "Ich habe den Vertrag gelesen.",
            "Das müssen Sie nicht in den Vertrag schreiben.",
            "Können Sie mir eine E-Mail schreiben?",
            "Ich schreibe es mir auf.",
            "Das brauche ich nicht schriftlich.",
            # Somebody who rents:
            "Steht das schon im Vertrag, oder habe ich das übersehen?",
            "Sie müssen das nicht aufschreiben, ich glaube Ihnen das.",
            "Ich schreibe mir das schnell auf, damit ich es nicht vergesse.",
            "Könnten Sie mir den Vertrag noch einmal per E-Mail schicken?",
            "Könnten Sie diesen Satz bitte aus dem Vertrag streichen?",
            "Vergessen Sie das mit dem Fenster bitte nicht.",
            "Wo muss ich den Vertrag denn unterschreiben, hier unten?",
            "Ich nehme den Vertrag lieber mit nach Hause und lese ihn noch einmal in Ruhe.",
            # Learners:
            "Das müssen Sie nicht extra in den Vertrag schreiben.",
            "Wo steht das denn im Vertrag?",
            "Könnten Sie mir den Vertrag noch einmal schicken?",
            "Könnten Sie das Fenster bitte noch diese Woche reparieren?",
            "Ach so, das steht schon im Vertrag, auf Seite vier.",
            "Ich habe den Vertrag noch nicht unterschrieben, weil ich muss ihn zuerst lesen.",
            # Somebody who gets stuck:
            "Im Vertrag steht viel.",
            "Ist das der Vertrag?",
            "Den Vertrag habe ich zu Hause.",
            "Schreiben Sie mir bitte eine Nachricht.",
            "Das haben wir schon schriftlich.",
            "Schreiben Sie mir Ihre Nummer auf?",
            "Könnten Sie mir bitte Ihre Telefonnummer aufschreiben?",
            "Kann ich den Vertrag haben?",
            "Ich glaube Ihnen das.",
            "Ist gut, danke.",
            # A teacher, as their learners say it and as people do:
            "Steht das schon im Vertrag?",
            "Könnten Sie mir den Vertrag bitte noch einmal schicken?",
            "Das müssen Sie nicht in den Vertrag schreiben, ich glaube Ihnen das.",
            "Ich schreibe mir das Datum gleich in den Kalender.",
            "Könnten Sie mir erklären, was hier im Vertrag steht?",
            "Gut, dann unterschreibe ich den Vertrag jetzt.",
            # Somebody else who rents:
            "Steht das schon im Vertrag, oder habe ich das überlesen?",
            "Das brauchen Sie nicht extra aufzuschreiben, ich vertraue Ihnen.",
            "Könnten Sie mir den Vertrag noch mal per Mail schicken?",
            "Könnten Sie diesen Satz aus dem Vertrag streichen?",
            "Ich schreibe mir das in den Kalender, dann vergesse ich es nicht.",
            "Wo muss ich denn unterschreiben, hier unten?",
            "Dann rufe ich Sie Ende des Monats noch mal an und erinnere Sie an das Fenster.",
            "Den Vertrag habe ich Ihnen gestern schon unterschrieben zurückgeschickt.",
            "Gut, dann brauchen wir das nicht schriftlich.",
            # Of what is written there:
            "Ich habe gelesen, dass das schon drinsteht.",
            "Können Sie mir einen Satz erklären?",
        ],
    },
}


def _after_a2() -> list[str]:
    """The sentences of every unit after A2: of those that are live, and of those that wait."""
    found = [*authored(), *(u.content() for u in units())]
    return [p.de for t in found if t.course and t.course.mission and t.level not in BEGINNERS
            for p in t.course.mission.phrases]


@pytest.mark.parametrize("sentence", TRIED)
def test_what_says_the_same_counts_and_what_does_not_does_not(sentence):
    tried = TRIED[sentence]
    assert [x for x in tried["right"] if not got_across(sentence, [x])] == []
    assert [x for x in tried["wrong"] if got_across(sentence, [x])] == []


@pytest.mark.parametrize("sentence", TRIED)
def test_it_counts_in_the_middle_of_a_long_turn(sentence):
    before, after = "Ja, das verstehe ich.", "Das ist sehr nett von Ihnen."
    for said in TRIED[sentence]["right"]:
        assert got_across(sentence, ["Guten Tag.", f"{before} {said} {after}"]), said


def test_one_sentence_does_not_count_for_another():
    """(What says two things in one go is said in two sentences here.)"""
    for sentence, tried in TRIED.items():
        for other in TRIED.keys() - {sentence}:
            assert [x for x in tried["right"] if got_across(other, [x])] == [], (sentence, other)


def test_every_sentence_after_a2_is_tried_out():
    assert set(_after_a2()) <= set(TRIED)
    for sentence, tried in TRIED.items():
        assert min(len(tried["right"]), len(tried["wrong"])) >= 8, sentence


def test_no_way_is_left_from_a_sentence_that_was_changed():
    assert set(WAYS) <= set(_after_a2())
