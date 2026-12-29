-- Content: units_a0_to_a2 (2026-12-29).
-- 32 pieces, 44 topics, 4 compositions, 0 grammar cards, 0 card compositions, 0 retired.
--
-- Written by scripts/pieces.py seed from content/: only what changed since the
-- last seed, only rows whose owner is `repo`, never a row edited by hand (those
-- are named in a warning as this runs). The rows are live at once: they were
-- checked when this was written.
--
-- Changed: adresse, adresse.article.1, adresse.dialogue.1, adresse.gap.1, adresse.hear_pick.1, adresse.hear_word.1, adresse.listen.1, adresse.match.1, adresse.words.1, arzt, ausbildung_studium, auto_bahn, baecker, bahnhof, bargeld, bewerbung, deutschkurs, deutschkurs.article.1, deutschkurs.dialogue.1, deutschkurs.gap.1, deutschkurs.hear_pick.1, deutschkurs.hear_word.1, deutschkurs.listen.1, deutschkurs.match.1, deutschkurs.words.1, ehrenamt, erfolg, ernaehrung, erreichbarkeit, familie, gute_rede, handy_schule, haustiere, hoeflichkeit, homeoffice, ironie, ki_alltag, klimaschutz, kulturfoerderung, medien_vertrauen, mieten, nostalgie, online_einkaufen, perfektionismus, reisen, schule, social_media, sprache_identitaet, stadt_land, streitkultur, supermarkt, telefon, tourismus, uebersetzen, uhrzeit, uhrzeit.article.1, uhrzeit.dialogue.1, uhrzeit.gap.1, uhrzeit.hear_pick.1, uhrzeit.hear_word.1, uhrzeit.listen.1, uhrzeit.match.1, uhrzeit.words.1, vier_tage_woche, wetter, wetter.article.1, wetter.dialogue.1, wetter.gap.1, wetter.hear_pick.1, wetter.hear_word.1, wetter.listen.1, wetter.match.1, wetter.words.1, wochenende, wohnen_im_alter, wohnung
--
-- Way back: check out content/ as it was before this change and run
--   uv run python scripts/pieces.py seed --name undo_units_a0_to_a2
-- which writes the migration that puts these rows back (a piece that was new
-- is then retired, never deleted). Then
--   delete from supabase_migrations.schema_migrations where version = '20261228130000';
-- is NOT needed: the undo is a migration of its own.

-- seed: written by scripts/pieces.py seed from content/; edit those, not this
select set_config('app.pieces_seed', 'on', false);
select set_config('app.pieces_catalog', '01b8eec0522b5046.9cc768aa.898456', false);

-- Out of the way first: a place is unique.
update public.topics set position = position + 10000
where id in ('deutschkurs', 'uhrzeit', 'wetter', 'adresse', 'baecker', 'supermarkt', 'wochenende', 'familie', 'arzt', 'bahnhof', 'wohnung', 'telefon', 'reisen', 'homeoffice', 'social_media', 'auto_bahn', 'online_einkaufen', 'haustiere', 'stadt_land', 'ehrenamt', 'mieten', 'bewerbung', 'bargeld', 'klimaschutz', 'ausbildung_studium', 'ernaehrung', 'ki_alltag', 'handy_schule', 'wohnen_im_alter', 'vier_tage_woche', 'medien_vertrauen', 'kulturfoerderung', 'erreichbarkeit', 'schule', 'tourismus', 'hoeflichkeit', 'sprache_identitaet', 'perfektionismus', 'uebersetzen', 'ironie', 'erfolg', 'gute_rede', 'nostalgie', 'streitkultur') and owner = 'repo' and not hand_edited;

insert into public.topics
  (id, position, level, title_de, title_en, blurb_de, blurb_en, drawing, minutes, course, status, owner)
values
  ('deutschkurs', 4, 'A0', 'Im Deutschkurs', 'In the German class', 'Nach einem Wort fragen', 'Asking what something is called', 'deutschkurs', 2, '{"unit": 5, "mission": {"role": {"m": "Lehrer", "f": "Lehrerin", "en": "teacher"}, "situation": {"de": "Du bist im Deutschkurs und fragst nach einem Wort.", "en": "You''re in your German class and ask what something is called."}, "phrases": [{"de": "Ich habe eine Frage.", "en": "I have a question."}, {"de": "Wie heißt … auf Deutsch?", "en": "What''s … in German?"}, {"de": "Ah, ein Heft! Vielen Dank!", "en": "Ah, an exercise book! Thank you very much!"}], "opening": {"m": "Wir spielen: Du bist im Deutschkurs, ich bin der Lehrer.", "f": "Wir spielen: Du bist im Deutschkurs, ich bin die Lehrerin."}}}'::jsonb, 'published', 'repo'),
  ('uhrzeit', 5, 'A0', 'Wie spät ist es?', 'What time is it?', 'Nach der Uhrzeit fragen', 'Asking the time', 'uhrzeit', 2, '{"unit": 6, "mission": {"role": {"m": "Mann", "f": "Frau", "en": "person at the bus stop"}, "situation": {"de": "Du wartest auf den Bus und fragst nach der Uhrzeit.", "en": "You''re waiting for the bus and ask what time it is."}, "phrases": [{"de": "Entschuldigung! Wie spät ist es?", "en": "Excuse me! What time is it?"}, {"de": "Schon … Uhr? Vielen Dank!", "en": "… o''clock already? Thank you very much!"}, {"de": "Oh, da kommt der Bus!", "en": "Oh, here comes the bus!"}], "opening": {"m": "Wir spielen: Wir warten beide auf den Bus.", "f": "Wir spielen: Wir warten beide auf den Bus."}}}'::jsonb, 'published', 'repo'),
  ('wetter', 6, 'A0', 'Das Wetter heute', 'Today''s weather', 'Über das Wetter sprechen', 'Talking about the weather', 'wetter', 2, '{"unit": 7, "mission": {"role": {"m": "Taxifahrer", "f": "Taxifahrerin", "en": "taxi driver"}, "situation": {"de": "Du sitzt im Taxi und sprichst über das Wetter.", "en": "You''re in a taxi, talking about the weather."}, "phrases": [{"de": "Heute ist es …", "en": "It''s … today."}, {"de": "Und morgen? Regen?", "en": "And tomorrow? Rain?"}, {"de": "Oh, wie schön!", "en": "Oh, how lovely!"}], "opening": {"m": "Wir spielen: Du sitzt im Taxi, ich bin der Fahrer.", "f": "Wir spielen: Du sitzt im Taxi, ich bin die Fahrerin."}}}'::jsonb, 'published', 'repo'),
  ('adresse', 7, 'A0', 'Adresse und Telefonnummer', 'Address and phone number', 'Eine Pizza am Telefon bestellen', 'Ordering a pizza by phone', 'adresse', 2, '{"unit": 8, "mission": {"role": {"m": "Pizzabäcker", "f": "Pizzabäckerin", "en": "pizza chef"}, "situation": {"de": "Du wohnst in der Gartenstraße fünf und bestellst am Telefon eine Pizza.", "en": "You live at number five, Gartenstraße, and order a pizza by phone."}, "phrases": [{"de": "Eine Pizza, bitte!", "en": "A pizza, please!"}, {"de": "Gartenstraße fünf.", "en": "Number five, Gartenstraße."}, {"de": "Null acht null, zwei fünf acht.", "en": "Zero eight zero, two five eight."}], "opening": {"m": "Wir spielen: Du bestellst eine Pizza, ich bin der Pizzabäcker.", "f": "Wir spielen: Du bestellst eine Pizza, ich bin die Pizzabäckerin."}}}'::jsonb, 'published', 'repo'),
  ('baecker', 8, 'A1', 'Beim Bäcker', 'At the bakery', 'Brot und Brötchen kaufen', 'Buying bread and rolls', 'bakery', 4, '{"unit": 1, "mission": {"role": {"m": "Verkäufer", "f": "Verkäuferin", "en": "shop assistant"}, "situation": {"de": "Du bist in der Bäckerei und kaufst Brot und Brötchen.", "en": "You''re at the bakery, buying bread and rolls."}, "phrases": [{"de": "Ich hätte gern …", "en": "I''d like …"}, {"de": "Kann ich mit Karte bezahlen?", "en": "Can I pay by card?"}, {"de": "Danke, Ihnen auch!", "en": "Thanks, you too!"}], "opening": {"m": "Wir spielen: Du bist in der Bäckerei, ich bin der Verkäufer.", "f": "Wir spielen: Du bist in der Bäckerei, ich bin die Verkäuferin."}}}'::jsonb, 'published', 'repo'),
  ('supermarkt', 9, 'A1', 'Im Supermarkt', 'At the supermarket', 'Fragen, wo etwas ist, und bezahlen', 'Asking where things are, and paying', 'supermarkt', 4, '{"unit": 2, "mission": {"role": {"m": "Verkäufer", "f": "Verkäuferin", "en": "shop assistant"}, "situation": {"de": "Du bist im Supermarkt, suchst etwas und bezahlst an der Kasse.", "en": "You''re at the supermarket, looking for something, then paying."}, "phrases": [{"de": "Wo finde ich …?", "en": "Where do I find …?"}, {"de": "Ich kaufe noch …", "en": "I''ll also buy …"}, {"de": "Mit Karte, bitte.", "en": "By card, please."}], "opening": {"m": "Wir spielen: Du bist im Supermarkt, ich bin der Verkäufer.", "f": "Wir spielen: Du bist im Supermarkt, ich bin die Verkäuferin."}}}'::jsonb, 'published', 'repo'),
  ('wochenende', 10, 'A1', 'Dein Wochenende', 'Your weekend', 'Pläne mit Freunden machen', 'Making plans with friends', 'weekend', 4, '{"unit": 3, "mission": {"role": {"m": "Freund", "f": "Freundin", "en": "friend"}, "situation": {"de": "Du machst Pläne für das Wochenende.", "en": "You make plans for the weekend."}, "phrases": [{"de": "Am Samstag … ich …", "en": "On Saturday I …"}, {"de": "Hast du Zeit?", "en": "Do you have time?"}, {"de": "Ja, gern!", "en": "Yes, I''d love to!"}], "opening": {"m": "Wir spielen: Wir sind Freunde und machen Pläne für das Wochenende.", "f": "Wir spielen: Wir sind Freunde und machen Pläne für das Wochenende."}}}'::jsonb, 'published', 'repo'),
  ('familie', 11, 'A1', 'Meine Familie', 'My family', 'Über deine Familie sprechen', 'Talking about your family', 'familie', 4, '{"unit": 4, "mission": {"role": {"m": "Freund", "f": "Freundin", "en": "friend"}, "situation": {"de": "Du zeigst ein Foto und sprichst über deine Familie.", "en": "You show a photo and talk about your family."}, "phrases": [{"de": "Das ist mein Bruder.", "en": "This is my brother."}, {"de": "Er ist … Jahre alt.", "en": "He is … years old."}, {"de": "Ich habe keine Schwester.", "en": "I don''t have a sister."}], "opening": {"m": "Wir spielen: Du zeigst mir ein Foto von deiner Familie.", "f": "Wir spielen: Du zeigst mir ein Foto von deiner Familie."}}}'::jsonb, 'published', 'repo'),
  ('arzt', 12, 'A2', 'Beim Arzt', 'At the doctor''s', 'Sagen, was wehtut', 'Saying what hurts', 'doctor', 5, '{"unit": 1, "mission": {"role": {"m": "Arzt", "f": "Ärztin", "en": "doctor"}, "situation": {"de": "Du bist krank und sagst in der Praxis, was dir fehlt.", "en": "You''re ill and say at the doctor''s what''s wrong."}, "phrases": [{"de": "Ich habe seit gestern …", "en": "Since yesterday I''ve had …"}, {"de": "Mir tut … weh.", "en": "My … hurts."}, {"de": "Brauche ich ein Rezept?", "en": "Do I need a prescription?"}], "opening": {"m": "Wir spielen: Du bist krank und kommst in die Praxis. Ich bin der Arzt.", "f": "Wir spielen: Du bist krank und kommst in die Praxis. Ich bin die Ärztin."}}}'::jsonb, 'published', 'repo'),
  ('bahnhof', 13, 'A2', 'Am Bahnhof', 'At the station', 'Eine Fahrkarte kaufen', 'Buying a ticket', 'station', 5, '{"unit": 2, "mission": {"role": {"m": "Bahnmitarbeiter", "f": "Bahnmitarbeiterin", "en": "ticket clerk"}, "situation": {"de": "Du bist am Bahnhof und kaufst eine Fahrkarte.", "en": "You''re at the station, buying a ticket."}, "phrases": [{"de": "Ich möchte nach … fahren.", "en": "I''d like to go to …"}, {"de": "Hin und zurück, bitte.", "en": "A return, please."}, {"de": "Wie viel kostet die Fahrkarte?", "en": "How much is the ticket?"}], "opening": {"m": "Wir spielen: Du bist am Bahnhof, ich bin der Mitarbeiter am Schalter.", "f": "Wir spielen: Du bist am Bahnhof, ich bin die Mitarbeiterin am Schalter."}}}'::jsonb, 'published', 'repo'),
  ('wohnung', 14, 'A2', 'Wohnung suchen', 'Looking for a flat', 'Eine Wohnung ansehen und nachfragen', 'Viewing a flat and asking questions', 'wohnung', 5, '{"unit": 3, "mission": {"role": {"m": "Vermieter", "f": "Vermieterin", "en": "landlord"}, "situation": {"de": "Du siehst dir eine Wohnung an und stellst Fragen.", "en": "You''re viewing a flat and asking questions."}, "phrases": [{"de": "Ich suche eine Wohnung mit …", "en": "I''m looking for a flat with …"}, {"de": "Gibt es …?", "en": "Is there …?"}, {"de": "Wie hoch ist die Miete?", "en": "How much is the rent?"}], "opening": {"m": "Wir spielen: Du siehst dir eine Wohnung an, ich bin der Vermieter.", "f": "Wir spielen: Du siehst dir eine Wohnung an, ich bin die Vermieterin."}}}'::jsonb, 'published', 'repo'),
  ('telefon', 15, 'A2', 'Ein Termin am Telefon', 'Making an appointment by phone', 'Am Telefon einen Termin ausmachen', 'Arranging an appointment on the phone', 'telefon', 5, '{"unit": 4, "mission": {"role": {"m": "Friseur", "f": "Friseurin", "en": "hairdresser"}, "situation": {"de": "Du rufst im Friseursalon an und machst einen Termin.", "en": "You call the hair salon and make an appointment."}, "phrases": [{"de": "Ich möchte gern einen Termin.", "en": "I''d like an appointment."}, {"de": "Geht es auch am Nachmittag?", "en": "Is the afternoon possible too?"}, {"de": "Das passt mir gut.", "en": "That suits me well."}], "opening": {"m": "Wir spielen: Du rufst im Friseursalon an, ich bin der Friseur.", "f": "Wir spielen: Du rufst im Friseursalon an, ich bin die Friseurin."}}}'::jsonb, 'published', 'repo'),
  ('reisen', 16, 'B1', 'Allein reisen oder in der Gruppe?', 'Travelling alone or in a group?', 'Zwei Arten zu reisen im Vergleich', 'Two ways of travelling compared', 'reisen', 6, null, 'published', 'repo'),
  ('homeoffice', 17, 'B1', 'Homeoffice oder Büro?', 'Working from home or at the office?', 'Für und gegen das Arbeiten zu Hause', 'For and against working from home', 'homeoffice', 6, null, 'published', 'repo'),
  ('social_media', 18, 'B1', 'Social Media im Alltag', 'Social media in everyday life', 'Vor- und Nachteile sozialer Medien', 'The pros and cons of social media', 'social_media', 6, null, 'published', 'repo'),
  ('auto_bahn', 19, 'B1', 'Auto, Bus oder Bahn?', 'Car, bus or train?', 'Für und gegen ein eigenes Auto', 'For and against having your own car', 'auto_bahn', 6, null, 'published', 'repo'),
  ('online_einkaufen', 20, 'B1', 'Online einkaufen', 'Shopping online', 'Für und gegen das Einkaufen im Internet', 'For and against shopping online', 'online_einkaufen', 6, null, 'published', 'repo'),
  ('haustiere', 21, 'B1', 'Haustiere in der Stadt', 'Pets in the city', 'Für und gegen ein Haustier in der Stadtwohnung', 'For and against keeping a pet in a city flat', 'haustiere', 6, null, 'published', 'repo'),
  ('stadt_land', 22, 'B1', 'Stadt oder Land?', 'City or countryside?', 'Wohnen in der Stadt und auf dem Land vergleichen', 'Comparing life in the city and in the country', 'stadt_land', 6, null, 'published', 'repo'),
  ('ehrenamt', 23, 'B1', 'Ehrenamt', 'Volunteering', 'Für und gegen ein soziales Jahr für alle', 'For and against a year of service for everyone', 'ehrenamt', 6, null, 'published', 'repo'),
  ('mieten', 24, 'B2', 'Mieten in der Stadt', 'Renting in the city', 'Mieten oder kaufen: Vor- und Nachteile abwägen', 'Renting or buying: weighing up the pros and cons', 'mieten', 7, null, 'published', 'repo'),
  ('bewerbung', 25, 'B2', 'Das Bewerbungsgespräch', 'The job interview', 'Ehrlichkeit und Selbstdarstellung im Bewerbungsgespräch', 'Honesty and self-presentation in a job interview', 'bewerbung', 7, null, 'published', 'repo'),
  ('bargeld', 26, 'B2', 'Bargeld oder Karte?', 'Cash or card?', 'Bequemlichkeit oder Datenschutz beim Bezahlen', 'Convenience or privacy when paying', 'bargeld', 7, null, 'published', 'repo'),
  ('klimaschutz', 27, 'B2', 'Klimaschutz im Alltag', 'Climate action in everyday life', 'Die Rolle des Einzelnen und der Politik', 'The role of individuals and of government', 'klimaschutz', 7, null, 'published', 'repo'),
  ('ausbildung_studium', 28, 'B2', 'Ausbildung oder Studium?', 'Apprenticeship or degree?', 'Zwei Wege in den Beruf vergleichen', 'Comparing two routes into a career', 'ausbildung_studium', 7, null, 'published', 'repo'),
  ('ernaehrung', 29, 'B2', 'Weniger Fleisch essen?', 'Should we eat less meat?', 'Ernährung zwischen Privatsache und Verantwortung', 'What we eat: a private matter or a shared responsibility?', 'ernaehrung', 7, null, 'published', 'repo'),
  ('ki_alltag', 30, 'B2', 'Künstliche Intelligenz im Alltag', 'Artificial intelligence in everyday life', 'Chancen und Risiken von KI im Alltag', 'Opportunities and risks of AI in everyday life', 'ki_alltag', 7, null, 'published', 'repo'),
  ('handy_schule', 31, 'B2', 'Handys in der Schule', 'Phones at school', 'Für und gegen ein Handyverbot in der Schule', 'For and against banning phones in schools', 'handy_schule', 7, null, 'published', 'repo'),
  ('wohnen_im_alter', 32, 'C1', 'Wohnen im Alter', 'Living arrangements in later life', 'Zu Hause bleiben oder in eine Hausgemeinschaft ziehen', 'Staying in your own home or moving into shared housing', 'wohnen_im_alter', 8, null, 'published', 'repo'),
  ('vier_tage_woche', 33, 'C1', 'Die Vier-Tage-Woche', 'The four-day week', 'Für und gegen eine kürzere Arbeitswoche', 'For and against a shorter working week', 'vier_tage_woche', 8, null, 'published', 'repo'),
  ('medien_vertrauen', 34, 'C1', 'Medien und Vertrauen', 'Media and trust', 'Klassische Medien und soziale Netzwerke im Vergleich', 'Traditional media and social networks compared', 'medien_vertrauen', 8, null, 'published', 'repo'),
  ('kulturfoerderung', 35, 'C1', 'Geld für Kultur?', 'Public money for the arts?', 'Für und gegen die öffentliche Förderung von Kultur', 'For and against public funding of the arts', 'kulturfoerderung', 8, null, 'published', 'repo'),
  ('erreichbarkeit', 36, 'C1', 'Immer erreichbar', 'Always available', 'Für und gegen ständige Erreichbarkeit im Beruf', 'For and against being contactable for work at all hours', 'erreichbarkeit', 8, null, 'published', 'repo'),
  ('schule', 37, 'C1', 'Schule neu denken', 'Rethinking school', 'Für und gegen Noten in der Schule', 'For and against grades at school', 'schule', 8, null, 'published', 'repo'),
  ('tourismus', 38, 'C1', 'Beliebte Reiseziele', 'Popular destinations', 'Für und gegen eine Begrenzung der Besucherzahlen', 'For and against a cap on visitor numbers', 'tourismus', 8, null, 'published', 'repo'),
  ('hoeflichkeit', 39, 'C1', 'Höflichkeit und Direktheit', 'Politeness and directness', 'Zwischen Offenheit und Takt', 'Between openness and tact', 'hoeflichkeit', 8, null, 'published', 'repo'),
  ('sprache_identitaet', 40, 'C2', 'Sprache und Identität', 'Language and identity', 'Zwischen Dialekt und Hochdeutsch', 'Between dialect and standard German', 'sprache_identitaet', 9, null, 'published', 'repo'),
  ('perfektionismus', 41, 'C2', 'Perfektionismus', 'Perfectionism', 'Zwischen hohem Anspruch und Stillstand', 'Between high standards and paralysis', 'perfektionismus', 9, null, 'published', 'repo'),
  ('uebersetzen', 42, 'C2', 'Übersetzen', 'Translating', 'Zwischen Worttreue und Freiheit', 'Between faithfulness and freedom', 'uebersetzen', 9, null, 'published', 'repo'),
  ('ironie', 43, 'C2', 'Ironie und Humor', 'Irony and humour', 'Ironie und Witz im Berufsalltag', 'Irony and wit at work', 'ironie', 9, null, 'published', 'repo'),
  ('erfolg', 44, 'C2', 'Erfolg: Verdienst oder Glück?', 'Success: merit or luck?', 'Was hinter einem Erfolg wirklich steckt', 'What really lies behind success', 'erfolg', 9, null, 'published', 'repo'),
  ('gute_rede', 45, 'C2', 'Die gute Rede', 'What makes a good speech', 'Wie eine Rede ihr Publikum erreicht', 'How a speech reaches its audience', 'gute_rede', 9, null, 'published', 'repo'),
  ('nostalgie', 46, 'C2', 'Nostalgie', 'Nostalgia', 'Wenn früher alles besser war', 'When everything was better in the old days', 'nostalgie', 9, null, 'published', 'repo'),
  ('streitkultur', 47, 'C2', 'Streitkultur', 'The art of disagreeing', 'Wie man Konflikte austrägt oder vermeidet', 'Facing conflict or avoiding it', 'streitkultur', 9, null, 'published', 'repo')
on conflict (id) do update set
  position = excluded.position, level = excluded.level,
  title_de = excluded.title_de, title_en = excluded.title_en,
  blurb_de = excluded.blurb_de, blurb_en = excluded.blurb_en,
  drawing = excluded.drawing, minutes = excluded.minutes,
  course = excluded.course, status = excluded.status
where public.topics.owner = 'repo' and not public.topics.hand_edited;

insert into public.pieces
  (id, type, v, data, topic_id, level, pattern_key, lemmas, tags, status, owner, origin)
values
  ('deutschkurs.words.1', 'words', 1, '{"words": [{"id": "frage", "de": "Frage", "pos": "noun", "en": "question", "drawing": "question", "article": "die", "plural": "Fragen"}, {"id": "heft", "de": "Heft", "pos": "noun", "en": "exercise book", "drawing": "exercise_book", "article": "das", "plural": "Hefte"}, {"id": "buch", "de": "Buch", "pos": "noun", "en": "book", "drawing": "book", "article": "das", "plural": "Bücher"}, {"id": "stift", "de": "Stift", "pos": "noun", "en": "pen, pencil", "drawing": "pen", "article": "der", "plural": "Stifte"}, {"id": "tafel", "de": "Tafel", "pos": "noun", "en": "board", "drawing": "board", "article": "die", "plural": "Tafeln"}, {"id": "auf_deutsch", "de": "auf Deutsch", "pos": "phrase", "en": "in German", "drawing": "in_german", "example": {"de": "Wie heißt das auf Deutsch, bitte?", "en": "What''s this called in German, please?"}}]}'::jsonb, 'deutschkurs', 'A0', null, array['Frage', 'Heft', 'Buch', 'Stift', 'Tafel', 'auf Deutsch']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.listen.1', 'listen', 1, '{}'::jsonb, 'deutschkurs', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.dialogue.1', 'dialogue', 1, '{"partner": {"de": "Lehrerin", "en": "Teacher"}, "lines": [{"id": "l1", "who": "partner", "de": "Guten Morgen! Hast du eine Frage?", "en": "Good morning! Do you have a question?"}, {"id": "l2", "who": "learner", "choices": [{"de": "Ja! Wie heißt das auf Deutsch, bitte?", "en": "Yes! What''s this called in German, please?"}, {"de": "Ja! Zwei Kaffee mit Milch, bitte.", "en": "Yes! Two coffees with milk, please."}, {"de": "Ja! Ich komme aus Spanien.", "en": "Yes! I''m from Spain."}]}, {"id": "l3", "who": "partner", "de": "Das ist ein Heft. Hier, bitte!", "en": "That''s an exercise book. Here you are!"}, {"id": "l4", "who": "learner", "choices": [{"de": "Ah, ein Heft! Vielen Dank!", "en": "Ah, an exercise book! Thank you very much!"}, {"de": "Ah, ein Tee! Vielen Dank!", "en": "Ah, a tea! Thank you very much!"}, {"de": "Ah, zwei Euro! Vielen Dank!", "en": "Ah, two euros! Thank you very much!"}]}]}'::jsonb, 'deutschkurs', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.hear_word.1', 'hear_word', 1, '{"word": "heft", "options": ["heft", "buch", "stift"]}'::jsonb, 'deutschkurs', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.article.1', 'article', 1, '{"noun": "Heft", "article": "das", "en": "the exercise book"}'::jsonb, null, 'A0', 'gender.noun', array['Heft']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.match.1', 'match', 1, '{"pictures": true, "pairs": [{"de": "das Buch", "en": "book", "drawing": "book"}, {"de": "der Stift", "en": "pen", "drawing": "pen"}, {"de": "die Tafel", "en": "board", "drawing": "board"}]}'::jsonb, null, 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.gap.1', 'gap', 1, '{"sentence": "Ich ___ eine Frage.", "options": ["habe", "hast", "haben"], "en": "I have a question."}'::jsonb, null, 'A0', 'conjugation.sein_haben', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('deutschkurs.hear_pick.1', 'hear_pick', 1, '{"line": "l3", "options": ["Das ist ein Heft. Hier, bitte!", "Das ist ein Buch. Hier, bitte!", "Das ist ein Stift. Hier, bitte!"], "en": "That''s an exercise book. Here you are!"}'::jsonb, 'deutschkurs', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.words.1', 'words', 1, '{"words": [{"id": "uhr", "de": "Uhr", "pos": "noun", "en": "clock, watch", "drawing": "clock", "article": "die", "plural": "Uhren"}, {"id": "bus", "de": "Bus", "pos": "noun", "en": "bus", "drawing": "bus", "article": "der", "plural": "Busse"}, {"id": "mittag", "de": "Mittag", "pos": "noun", "en": "midday, noon", "drawing": "midday", "article": "der", "plural": "Mittage"}, {"id": "abend", "de": "Abend", "pos": "noun", "en": "evening", "drawing": "evening", "article": "der", "plural": "Abende"}, {"id": "spaet", "de": "spät", "pos": "adjective", "en": "late", "drawing": "late", "example": {"de": "Oh, es ist schon spät!", "en": "Oh, it''s late already!"}}, {"id": "entschuldigung", "de": "Entschuldigung", "pos": "phrase", "en": "excuse me", "drawing": "excuse_me", "example": {"de": "Entschuldigung! Wie spät ist es?", "en": "Excuse me! What time is it?"}}]}'::jsonb, 'uhrzeit', 'A0', null, array['Uhr', 'Bus', 'Mittag', 'Abend', 'spät', 'Entschuldigung']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.listen.1', 'listen', 1, '{}'::jsonb, 'uhrzeit', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.dialogue.1', 'dialogue', 1, '{"partner": {"de": "Mann", "en": "Man"}, "lines": [{"id": "l1", "who": "partner", "de": "Guten Abend! Oh, es ist schon spät!", "en": "Good evening! Oh, it''s late already!"}, {"id": "l2", "who": "learner", "choices": [{"de": "Entschuldigung! Wie spät ist es?", "en": "Excuse me! What time is it?"}, {"de": "Entschuldigung! Was kostet die Tasse?", "en": "Excuse me! How much is the cup?"}, {"de": "Entschuldigung! Wo ist der Stift?", "en": "Excuse me! Where''s the pen?"}]}, {"id": "l3", "who": "partner", "de": "Es ist jetzt acht Uhr. Da kommt der Bus!", "en": "It''s eight o''clock now. Here comes the bus!"}, {"id": "l4", "who": "learner", "choices": [{"de": "Acht Uhr? Vielen Dank!", "en": "Eight o''clock? Thank you very much!"}, {"de": "Acht Euro? Das ist billig!", "en": "Eight euros? That''s cheap!"}, {"de": "Zehn Uhr? Vielen Dank!", "en": "Ten o''clock? Thank you very much!"}]}]}'::jsonb, 'uhrzeit', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.hear_word.1', 'hear_word', 1, '{"word": "bus", "options": ["bus", "mittag", "abend"]}'::jsonb, 'uhrzeit', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.article.1', 'article', 1, '{"noun": "Uhr", "article": "die", "en": "the clock"}'::jsonb, null, 'A0', 'gender.noun', array['Uhr']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.match.1', 'match', 1, '{"pictures": true, "pairs": [{"de": "der Bus", "en": "bus", "drawing": "bus"}, {"de": "der Mittag", "en": "midday", "drawing": "midday"}, {"de": "der Abend", "en": "evening", "drawing": "evening"}]}'::jsonb, null, 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.gap.1', 'gap', 1, '{"sentence": "___ spät ist es in Tokio?", "options": ["Wie", "Was", "Wann"], "en": "What time is it in Tokyo?"}'::jsonb, null, 'A0', 'question.word', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('uhrzeit.hear_pick.1', 'hear_pick', 1, '{"line": "l3", "options": ["Es ist jetzt acht Uhr. Da kommt der Bus!", "Es ist jetzt zehn Uhr. Da kommt der Bus!", "Es ist jetzt elf Uhr. Da kommt der Bus!"], "en": "It''s eight o''clock now. Here comes the bus!"}'::jsonb, 'uhrzeit', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.words.1', 'words', 1, '{"words": [{"id": "regen", "de": "Regen", "pos": "noun", "en": "rain", "drawing": "rain", "article": "der"}, {"id": "schnee", "de": "Schnee", "pos": "noun", "en": "snow", "drawing": "snow", "article": "der"}, {"id": "wind", "de": "Wind", "pos": "noun", "en": "wind", "drawing": "wind", "article": "der", "plural": "Winde"}, {"id": "sonne", "de": "Sonne", "pos": "noun", "en": "sun", "drawing": "sun", "article": "die"}, {"id": "kalt", "de": "kalt", "pos": "adjective", "en": "cold", "drawing": "cold", "example": {"de": "Heute ist es kalt.", "en": "It''s cold today."}}, {"id": "warm", "de": "warm", "pos": "adjective", "en": "warm", "drawing": "warm", "example": {"de": "Aber morgen ist es warm.", "en": "But it''ll be warm tomorrow."}}]}'::jsonb, 'wetter', 'A0', null, array['Regen', 'Schnee', 'Wind', 'Sonne', 'kalt', 'warm']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.listen.1', 'listen', 1, '{}'::jsonb, 'wetter', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.dialogue.1', 'dialogue', 1, '{"partner": {"de": "Taxifahrerin", "en": "Taxi driver"}, "lines": [{"id": "l1", "who": "partner", "de": "Guten Tag! Heute ist es kalt.", "en": "Hello! It''s cold today."}, {"id": "l2", "who": "learner", "choices": [{"de": "Ja, der Wind ist kalt!", "en": "Yes, the wind is cold!"}, {"de": "Ja, die Tasse ist billig!", "en": "Yes, the cup is cheap!"}, {"de": "Ja, das ist ein Stift!", "en": "Yes, that''s a pen!"}]}, {"id": "l3", "who": "partner", "de": "Aber morgen ist es warm. Die Sonne scheint!", "en": "But it''ll be warm tomorrow. The sun will be shining!"}, {"id": "l4", "who": "learner", "choices": [{"de": "Warm? Oh, wie schön!", "en": "Warm? Oh, how lovely!"}, {"de": "Milch? Ja, bitte!", "en": "Milk? Yes, please!"}, {"de": "Tom? Ich heiße Lena!", "en": "Tom? My name is Lena!"}]}]}'::jsonb, 'wetter', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.hear_word.1', 'hear_word', 1, '{"word": "regen", "options": ["regen", "schnee", "wind"]}'::jsonb, 'wetter', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.article.1', 'article', 1, '{"noun": "Wind", "article": "der", "en": "the wind"}'::jsonb, null, 'A0', 'gender.noun', array['Wind']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.match.1', 'match', 1, '{"pictures": true, "pairs": [{"de": "der Regen", "en": "rain", "drawing": "rain"}, {"de": "der Schnee", "en": "snow", "drawing": "snow"}, {"de": "die Sonne", "en": "sun", "drawing": "sun"}]}'::jsonb, null, 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.gap.1', 'gap', 1, '{"sentence": "In Berlin ___ es heute warm.", "options": ["ist", "sind", "bin"], "en": "It''s warm in Berlin today."}'::jsonb, null, 'A0', 'conjugation.sein_haben', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wetter.hear_pick.1', 'hear_pick', 1, '{"line": "l3", "options": ["Aber morgen ist es warm. Die Sonne scheint!", "Aber morgen ist es kalt. Die Sonne scheint!", "Aber heute ist es warm. Die Sonne scheint!"], "en": "But it''ll be warm tomorrow. The sun will be shining!"}'::jsonb, 'wetter', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.words.1', 'words', 1, '{"words": [{"id": "adresse", "de": "Adresse", "pos": "noun", "en": "address", "drawing": "address", "article": "die", "plural": "Adressen"}, {"id": "strasse", "de": "Straße", "pos": "noun", "en": "street, road", "drawing": "street", "article": "die", "plural": "Straßen"}, {"id": "haus", "de": "Haus", "pos": "noun", "en": "house", "drawing": "house", "article": "das", "plural": "Häuser"}, {"id": "handy", "de": "Handy", "pos": "noun", "en": "mobile phone", "drawing": "phone", "article": "das", "plural": "Handys"}, {"id": "telefonnummer", "de": "Telefonnummer", "pos": "noun", "en": "phone number", "drawing": "phone_number", "article": "die", "plural": "Telefonnummern"}, {"id": "null", "de": "null", "pos": "other", "en": "zero", "drawing": "zero", "example": {"de": "Null acht null, zwei fünf acht.", "en": "Zero eight zero, two five eight."}}]}'::jsonb, 'adresse', 'A0', null, array['Adresse', 'Straße', 'Haus', 'Handy', 'Telefonnummer', 'null']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.listen.1', 'listen', 1, '{}'::jsonb, 'adresse', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.dialogue.1', 'dialogue', 1, '{"partner": {"de": "Pizzabäcker", "en": "Pizza chef"}, "lines": [{"id": "l1", "who": "partner", "de": "Eine Pizza, gern! Und die Adresse, bitte?", "en": "One pizza, certainly! And the address, please?"}, {"id": "l2", "who": "learner", "choices": [{"de": "Gartenstraße fünf.", "en": "Number five, Gartenstraße."}, {"de": "Fünf Uhr? Vielen Dank!", "en": "Five o''clock? Thank you very much!"}, {"de": "Fünf Tassen, bitte!", "en": "Five cups, please!"}]}, {"id": "l3", "who": "partner", "de": "Danke! Und die Telefonnummer?", "en": "Thank you! And the phone number?"}, {"id": "l4", "who": "learner", "choices": [{"de": "Null acht null, zwei fünf acht.", "en": "Zero eight zero, two five eight."}, {"de": "Es ist jetzt acht Uhr.", "en": "It''s eight o''clock now."}, {"de": "Ja, mit Milch und Zucker.", "en": "Yes, with milk and sugar."}]}]}'::jsonb, 'adresse', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.hear_word.1', 'hear_word', 1, '{"word": "strasse", "options": ["strasse", "haus", "adresse"]}'::jsonb, 'adresse', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.article.1', 'article', 1, '{"noun": "Haus", "article": "das", "en": "the house"}'::jsonb, null, 'A0', 'gender.noun', array['Haus']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.match.1', 'match', 1, '{"pictures": true, "pairs": [{"de": "die Telefonnummer", "en": "phone number", "drawing": "phone_number"}, {"de": "die Straße", "en": "street", "drawing": "street"}, {"de": "das Handy", "en": "mobile phone", "drawing": "phone"}]}'::jsonb, null, 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.gap.1', 'gap', 1, '{"sentence": "Wo ___ Sie?", "options": ["wohnen", "wohne", "wohnst"], "en": "Where do you live?"}'::jsonb, null, 'A0', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('adresse.hear_pick.1', 'hear_pick', 1, '{"line": "l4", "options": ["Null acht null, zwei fünf acht.", "Null fünf null, zwei fünf acht.", "Null acht null, zwei fünf zwei."], "en": "Zero eight zero, two five eight."}'::jsonb, 'adresse', 'A0', null, '{}'::text[], '{}'::text[], 'published', 'repo', 'authored')
on conflict (id) do update set
  v = excluded.v, data = excluded.data, topic_id = excluded.topic_id,
  level = excluded.level, pattern_key = excluded.pattern_key,
  lemmas = excluded.lemmas, tags = excluded.tags, status = excluded.status
where public.pieces.owner = 'repo' and not public.pieces.hand_edited;

delete from public.topic_pieces c using public.topics t
where c.topic_id = t.id and t.id = 'deutschkurs' and t.owner = 'repo' and not t.hand_edited;
insert into public.topic_pieces (topic_id, position, piece_id, optional)
select v.topic_id, v.position::smallint, v.piece_id, v.optional
from (values
    ('deutschkurs', 0, 'deutschkurs.words.1', false),
    ('deutschkurs', 1, 'deutschkurs.listen.1', true),
    ('deutschkurs', 2, 'deutschkurs.dialogue.1', false),
    ('deutschkurs', 3, 'deutschkurs.hear_word.1', true),
    ('deutschkurs', 4, 'deutschkurs.article.1', false),
    ('deutschkurs', 5, 'deutschkurs.match.1', false),
    ('deutschkurs', 6, 'deutschkurs.gap.1', false),
    ('deutschkurs', 7, 'deutschkurs.hear_pick.1', true)
  ) as v (topic_id, position, piece_id, optional)
  join public.topics t on t.id = v.topic_id and t.owner = 'repo' and not t.hand_edited;

delete from public.topic_pieces c using public.topics t
where c.topic_id = t.id and t.id = 'uhrzeit' and t.owner = 'repo' and not t.hand_edited;
insert into public.topic_pieces (topic_id, position, piece_id, optional)
select v.topic_id, v.position::smallint, v.piece_id, v.optional
from (values
    ('uhrzeit', 0, 'uhrzeit.words.1', false),
    ('uhrzeit', 1, 'uhrzeit.listen.1', true),
    ('uhrzeit', 2, 'uhrzeit.dialogue.1', false),
    ('uhrzeit', 3, 'uhrzeit.hear_word.1', true),
    ('uhrzeit', 4, 'uhrzeit.article.1', false),
    ('uhrzeit', 5, 'uhrzeit.match.1', false),
    ('uhrzeit', 6, 'uhrzeit.gap.1', false),
    ('uhrzeit', 7, 'uhrzeit.hear_pick.1', true)
  ) as v (topic_id, position, piece_id, optional)
  join public.topics t on t.id = v.topic_id and t.owner = 'repo' and not t.hand_edited;

delete from public.topic_pieces c using public.topics t
where c.topic_id = t.id and t.id = 'wetter' and t.owner = 'repo' and not t.hand_edited;
insert into public.topic_pieces (topic_id, position, piece_id, optional)
select v.topic_id, v.position::smallint, v.piece_id, v.optional
from (values
    ('wetter', 0, 'wetter.words.1', false),
    ('wetter', 1, 'wetter.listen.1', true),
    ('wetter', 2, 'wetter.dialogue.1', false),
    ('wetter', 3, 'wetter.hear_word.1', true),
    ('wetter', 4, 'wetter.article.1', false),
    ('wetter', 5, 'wetter.match.1', false),
    ('wetter', 6, 'wetter.gap.1', false),
    ('wetter', 7, 'wetter.hear_pick.1', true)
  ) as v (topic_id, position, piece_id, optional)
  join public.topics t on t.id = v.topic_id and t.owner = 'repo' and not t.hand_edited;

delete from public.topic_pieces c using public.topics t
where c.topic_id = t.id and t.id = 'adresse' and t.owner = 'repo' and not t.hand_edited;
insert into public.topic_pieces (topic_id, position, piece_id, optional)
select v.topic_id, v.position::smallint, v.piece_id, v.optional
from (values
    ('adresse', 0, 'adresse.words.1', false),
    ('adresse', 1, 'adresse.listen.1', true),
    ('adresse', 2, 'adresse.dialogue.1', false),
    ('adresse', 3, 'adresse.hear_word.1', true),
    ('adresse', 4, 'adresse.article.1', false),
    ('adresse', 5, 'adresse.match.1', false),
    ('adresse', 6, 'adresse.gap.1', false),
    ('adresse', 7, 'adresse.hear_pick.1', true)
  ) as v (topic_id, position, piece_id, optional)
  join public.topics t on t.id = v.topic_id and t.owner = 'repo' and not t.hand_edited;

-- Rows edited by hand are left as they are, and said here.
do $$
declare
  r record;
begin
  for r in select id from public.pieces where id = any(array['deutschkurs.words.1', 'deutschkurs.listen.1', 'deutschkurs.dialogue.1', 'deutschkurs.hear_word.1', 'deutschkurs.article.1', 'deutschkurs.match.1', 'deutschkurs.gap.1', 'deutschkurs.hear_pick.1', 'uhrzeit.words.1', 'uhrzeit.listen.1', 'uhrzeit.dialogue.1', 'uhrzeit.hear_word.1', 'uhrzeit.article.1', 'uhrzeit.match.1', 'uhrzeit.gap.1', 'uhrzeit.hear_pick.1', 'wetter.words.1', 'wetter.listen.1', 'wetter.dialogue.1', 'wetter.hear_word.1', 'wetter.article.1', 'wetter.match.1', 'wetter.gap.1', 'wetter.hear_pick.1', 'adresse.words.1', 'adresse.listen.1', 'adresse.dialogue.1', 'adresse.hear_word.1', 'adresse.article.1', 'adresse.match.1', 'adresse.gap.1', 'adresse.hear_pick.1']::text[])
      and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the piece % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.id;
  end loop;
  for r in select id from public.topics where id = any(array['adresse', 'arzt', 'ausbildung_studium', 'auto_bahn', 'baecker', 'bahnhof', 'bargeld', 'bewerbung', 'deutschkurs', 'ehrenamt', 'erfolg', 'ernaehrung', 'erreichbarkeit', 'familie', 'gute_rede', 'handy_schule', 'haustiere', 'hoeflichkeit', 'homeoffice', 'ironie', 'ki_alltag', 'klimaschutz', 'kulturfoerderung', 'medien_vertrauen', 'mieten', 'nostalgie', 'online_einkaufen', 'perfektionismus', 'reisen', 'schule', 'social_media', 'sprache_identitaet', 'stadt_land', 'streitkultur', 'supermarkt', 'telefon', 'tourismus', 'uebersetzen', 'uhrzeit', 'vier_tage_woche', 'wetter', 'wochenende', 'wohnen_im_alter', 'wohnung']::text[])
      and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the topic % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.id;
  end loop;
  for r in select pattern_key from public.grammar_cards
      where pattern_key = any('{}'::text[]) and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the grammar card % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.pattern_key;
  end loop;
end $$;

select set_config('app.pieces_seed', '', false);
select set_config('app.pieces_catalog', '', false);
-- end of seed
