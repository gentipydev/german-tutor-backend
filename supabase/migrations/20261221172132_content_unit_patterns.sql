-- Content: unit_patterns (2026-12-21).
-- 60 pieces, 0 topics, 0 compositions, 0 grammar cards, 0 card compositions, 0 retired.
--
-- Written by scripts/pieces.py seed from content/: only what changed since the
-- last seed, only rows whose owner is `repo`, never a row edited by hand (those
-- are named in a warning as this runs). The rows are live at once: they were
-- checked when this was written.
--
-- Changed: arzt.article.1, arzt.article.2, arzt.build.1, arzt.build.2, arzt.gap.1, arzt.gap.2, arzt.gap.3, baecker.article.1, baecker.article.2, baecker.build.1, baecker.build.2, baecker.gap.1, baecker.gap.2, bahnhof.article.1, bahnhof.article.2, bahnhof.build.1, bahnhof.build.2, bahnhof.gap.1, bahnhof.gap.2, bahnhof.gap.3, cafe.article.1, cafe.gap.1, familie.article.1, familie.article.2, familie.build.1, familie.build.2, familie.gap.1, familie.gap.2, hallo.article.1, hallo.gap.1, supermarkt.article.1, supermarkt.article.2, supermarkt.build.1, supermarkt.build.2, supermarkt.gap.1, supermarkt.gap.2, telefon.article.1, telefon.article.2, telefon.build.1, telefon.build.2, telefon.gap.1, telefon.gap.2, telefon.gap.3, wochenende.article.1, wochenende.article.2, wochenende.build.1, wochenende.build.2, wochenende.gap.1, wochenende.gap.2, woher.article.1, woher.gap.1, wohnung.article.1, wohnung.article.2, wohnung.build.1, wohnung.build.2, wohnung.gap.1, wohnung.gap.2, wohnung.gap.3, zahlen.article.1, zahlen.gap.1
--
-- Way back: check out content/ as it was before this change and run
--   uv run python scripts/pieces.py seed --name undo_unit_patterns
-- which writes the migration that puts these rows back (a piece that was new
-- is then retired, never deleted). Then
--   delete from supabase_migrations.schema_migrations where version = '20261221172132';
-- is NOT needed: the undo is a migration of its own.

-- seed: written by scripts/pieces.py seed from content/; edit those, not this
select set_config('app.pieces_seed', 'on', false);
select set_config('app.pieces_catalog', '79375087ed758554.3896c9cf.bec9d7', false);

insert into public.pieces
  (id, type, v, data, topic_id, level, pattern_key, lemmas, tags, status, owner, origin)
values
  ('hallo.article.1', 'article', 1, '{"noun": "Name", "article": "der", "en": "the name"}'::jsonb, null, 'A0', 'gender.noun', array['Name']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('hallo.gap.1', 'gap', 1, '{"sentence": "Ich ___ Tom.", "options": ["heiße", "heißt", "heißen"], "en": "My name is Tom."}'::jsonb, null, 'A0', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('cafe.article.1', 'article', 1, '{"noun": "Wasser", "article": "das", "en": "the water"}'::jsonb, null, 'A0', 'gender.noun', array['Wasser']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('cafe.gap.1', 'gap', 1, '{"sentence": "Ich ___ einen Tee.", "options": ["nehme", "nimmst", "nehmen"], "en": "I''ll have a tea."}'::jsonb, null, 'A0', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('woher.article.1', 'article', 1, '{"noun": "Stadt", "article": "die", "en": "the city"}'::jsonb, null, 'A0', 'gender.noun', array['Stadt']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('woher.gap.1', 'gap', 1, '{"sentence": "Ich ___ aus Spanien.", "options": ["komme", "kommst", "kommt"], "en": "I''m from Spain."}'::jsonb, null, 'A0', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('zahlen.article.1', 'article', 1, '{"noun": "Tasse", "article": "die", "en": "the cup"}'::jsonb, null, 'A0', 'gender.noun', array['Tasse']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('zahlen.gap.1', 'gap', 1, '{"sentence": "Die Tasse ___ zwei Euro.", "options": ["kostet", "kosten", "koste"], "en": "The cup costs two euros."}'::jsonb, null, 'A0', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.gap.1', 'gap', 1, '{"sentence": "Ich ___ gern ein Brot.", "options": ["hätte", "hat", "hätten"], "en": "I''d like a loaf of bread."}'::jsonb, null, 'A1', 'conjugation.sein_haben', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.article.1', 'article', 1, '{"noun": "Brezel", "article": "die", "en": "the pretzel"}'::jsonb, null, 'A1', 'gender.noun', array['Brezel']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.build.1', 'build', 1, '{"sentence": "___ ___ ___ zwei Brötchen, bitte.", "tiles": ["Ich", "hätte", "gern"], "en": "I''d like two rolls, please."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.gap.2', 'gap', 1, '{"sentence": "Das ___ 6,20 Euro.", "options": ["macht", "mache", "machst"], "en": "That comes to 6.20 euros."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.article.2', 'article', 1, '{"noun": "Kuchen", "article": "der", "en": "the cake"}'::jsonb, null, 'A1', 'gender.noun', array['Kuchen']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('baecker.build.2', 'build', 1, '{"sentence": "___ ___ ___ mit Karte bezahlen?", "tiles": ["Kann", "ich", "hier"], "en": "Can I pay by card here?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.gap.1', 'gap', 1, '{"sentence": "Wo ___ ich die Eier?", "options": ["finde", "findest", "findet"], "en": "Where can I find the eggs?"}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.article.1', 'article', 1, '{"noun": "Kasse", "article": "die", "en": "the checkout"}'::jsonb, null, 'A1', 'gender.noun', array['Kasse']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.build.1', 'build', 1, '{"sentence": "___ ___ ___ Äpfel.", "tiles": ["Ich", "kaufe", "noch"], "en": "I''ll get some apples too."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.gap.2', 'gap', 1, '{"sentence": "Ich zahle ___ Karte.", "options": ["mit", "von", "aus"], "en": "I''m paying by card."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.article.2', 'article', 1, '{"noun": "Apfel", "article": "der", "en": "the apple"}'::jsonb, null, 'A1', 'gender.noun', array['Apfel']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('supermarkt.build.2', 'build', 1, '{"sentence": "Wo ___ ___ ___?", "tiles": ["ist", "der", "Käse"], "en": "Where is the cheese?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.article.1', 'article', 1, '{"noun": "Wochenende", "article": "das", "en": "the weekend"}'::jsonb, null, 'A1', 'gender.noun', array['Wochenende']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.gap.1', 'gap', 1, '{"sentence": "Am Samstag ___ ich Fahrrad.", "options": ["fahre", "fährst", "fahren"], "en": "On Saturday I''m going cycling."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.build.1', 'build', 1, '{"sentence": "___ ___ am Sonntag ___?", "tiles": ["Hast", "du", "Zeit"], "en": "Are you free on Sunday?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.gap.2', 'gap', 1, '{"sentence": "Ich gehe am Sonntag ___ Kino.", "options": ["ins", "im", "in"], "en": "I''m going to the cinema on Sunday."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.article.2', 'article', 1, '{"noun": "Park", "article": "der", "en": "the park"}'::jsonb, null, 'A1', 'gender.noun', array['Park']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wochenende.build.2', 'build', 1, '{"sentence": "Wir ___ ___ ___ im Park.", "tiles": ["machen", "ein", "Picknick"], "en": "We''re having a picnic in the park."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.gap.1', 'gap', 1, '{"sentence": "Das ist ___ Bruder.", "options": ["mein", "meine", "meinen"], "en": "That''s my brother."}'::jsonb, null, 'A1', 'article.possessive', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.article.1', 'article', 1, '{"noun": "Schwester", "article": "die", "en": "the sister"}'::jsonb, null, 'A1', 'gender.noun', array['Schwester']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.build.1', 'build', 1, '{"sentence": "___ ___ ___ zwölf Jahre alt.", "tiles": ["Mein", "Bruder", "ist"], "en": "My brother is twelve years old."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.gap.2', 'gap', 1, '{"sentence": "Er ___ in Köln.", "options": ["arbeitet", "arbeite", "arbeiten"], "en": "He works in Cologne."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.article.2', 'article', 1, '{"noun": "Foto", "article": "das", "en": "the photo"}'::jsonb, null, 'A1', 'gender.noun', array['Foto']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('familie.build.2', 'build', 1, '{"sentence": "Ich ___ ___ ___.", "tiles": ["habe", "keine", "Schwester"], "en": "I don''t have a sister."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.gap.1', 'gap', 1, '{"sentence": "Mir ___ der Kopf weh.", "options": ["tut", "tue", "tun"], "en": "My head hurts."}'::jsonb, null, 'A2', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.article.1', 'article', 1, '{"noun": "Rezept", "article": "das", "en": "the prescription"}'::jsonb, null, 'A2', 'gender.noun', array['Rezept']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.build.1', 'build', 1, '{"sentence": "Ich ___ ___ ___.", "tiles": ["brauche", "einen", "Termin"], "en": "I need an appointment."}'::jsonb, null, 'A2', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.gap.2', 'gap', 1, '{"sentence": "Ich habe ___ zwei Tagen Husten.", "options": ["seit", "für", "um"], "en": "I''ve had a cough for two days."}'::jsonb, null, 'A2', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.article.2', 'article', 1, '{"noun": "Apotheke", "article": "die", "en": "the pharmacy"}'::jsonb, null, 'A2', 'gender.noun', array['Apotheke']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.build.2', 'build', 1, '{"sentence": "Ich ___ ___ ___ krank.", "tiles": ["bin", "seit", "Montag"], "en": "I''ve been ill since Monday."}'::jsonb, null, 'A2', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('arzt.gap.3', 'gap', 1, '{"sentence": "Gestern ___ ich eine Tablette genommen.", "options": ["habe", "bin", "hat"], "en": "Yesterday I took a tablet."}'::jsonb, null, 'A2', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.gap.1', 'gap', 1, '{"sentence": "Der Zug fährt ___ Gleis 7.", "options": ["von", "nach", "mit"], "en": "The train leaves from platform 7."}'::jsonb, null, 'A2', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.article.1', 'article', 1, '{"noun": "Fahrkarte", "article": "die", "en": "the ticket"}'::jsonb, null, 'A2', 'gender.noun', array['Fahrkarte']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.build.1', 'build', 1, '{"sentence": "___ ___ ___ nächste Zug nach Hamburg?", "tiles": ["Wann", "fährt", "der"], "en": "When does the next train to Hamburg leave?"}'::jsonb, null, 'A2', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.gap.2', 'gap', 1, '{"sentence": "In Köln müssen Sie ___.", "options": ["umsteigen", "umsteigt", "umsteige"], "en": "You have to change trains in Cologne."}'::jsonb, null, 'A2', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.article.2', 'article', 1, '{"noun": "Gleis", "article": "das", "en": "the platform"}'::jsonb, null, 'A2', 'gender.noun', array['Gleis']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('bahnhof.build.2', 'build', 1, '{"sentence": "Der Zug hat ___ ___ ___.", "tiles": ["zehn", "Minuten", "Verspätung"], "en": "The train is ten minutes late."}'::jsonb, null, 'A2', null, '{}'::text[], array['vocabulary']::text[], 'published', 'repo', 'authored'),
  ('bahnhof.gap.3', 'gap', 1, '{"sentence": "Wissen Sie, ob der Zug pünktlich ___?", "options": ["ist", "sind", "bist"], "en": "Do you know if the train is on time?"}'::jsonb, null, 'A2', 'conjugation.sein_haben', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.gap.1', 'gap', 1, '{"sentence": "Ich suche eine Wohnung mit zwei ___.", "options": ["Zimmern", "Zimmer", "Zimmers"], "en": "I''m looking for a flat with two rooms."}'::jsonb, null, 'A2', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.article.1', 'article', 1, '{"noun": "Küche", "article": "die", "en": "the kitchen"}'::jsonb, null, 'A2', 'gender.noun', array['Küche']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.build.1', 'build', 1, '{"sentence": "Die Wohnung ___ ___ ___ gut.", "tiles": ["gefällt", "mir", "sehr"], "en": "I like the flat very much."}'::jsonb, null, 'A2', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.gap.2', 'gap', 1, '{"sentence": "Gibt es ___ Balkon?", "options": ["einen", "ein", "eine"], "en": "Is there a balcony?"}'::jsonb, null, 'A2', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.article.2', 'article', 1, '{"noun": "Zimmer", "article": "das", "en": "the room"}'::jsonb, null, 'A2', 'gender.noun', array['Zimmer']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.build.2', 'build', 1, '{"sentence": "Ich ___ ___ ___ morgen schicken.", "tiles": ["kann", "Ihnen", "alles"], "en": "I can send you everything tomorrow."}'::jsonb, null, 'A2', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('wohnung.gap.3', 'gap', 1, '{"sentence": "Die Küche ist ___, weil sie zwei große Fenster hat.", "options": ["hell", "dunkel", "klein"], "en": "The kitchen is bright because it has two big windows."}'::jsonb, null, 'A2', null, '{}'::text[], array['vocabulary']::text[], 'published', 'repo', 'authored'),
  ('telefon.gap.1', 'gap', 1, '{"sentence": "___ Ihnen Mittwoch um halb vier?", "options": ["Passt", "Passen", "Passe"], "en": "Does Wednesday at half past three suit you?"}'::jsonb, null, 'A2', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('telefon.article.1', 'article', 1, '{"noun": "Woche", "article": "die", "en": "the week"}'::jsonb, null, 'A2', 'gender.noun', array['Woche']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('telefon.build.1', 'build', 1, '{"sentence": "Am Vormittag ___ ___ ___.", "tiles": ["muss", "ich", "arbeiten"], "en": "In the morning I have to work."}'::jsonb, null, 'A2', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('telefon.gap.2', 'gap', 1, '{"sentence": "Ich möchte gern einen ___ machen.", "options": ["Termin", "Kalender", "Nummer"], "en": "I''d like to make an appointment."}'::jsonb, null, 'A2', null, '{}'::text[], array['vocabulary']::text[], 'published', 'repo', 'authored'),
  ('telefon.article.2', 'article', 1, '{"noun": "Nachmittag", "article": "der", "en": "the afternoon"}'::jsonb, null, 'A2', 'gender.noun', array['Nachmittag']::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('telefon.build.2', 'build', 1, '{"sentence": "Bitte ___ ___ ___ vorher an.", "tiles": ["rufen", "Sie", "einen Tag"], "en": "Please call a day before."}'::jsonb, null, 'A2', 'conjugation.imperative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('telefon.gap.3', 'gap', 1, '{"sentence": "Wenn ich nicht kommen kann, ___ ich rechtzeitig ab.", "options": ["sage", "sagt", "sagen"], "en": "If I can''t come, I''ll cancel in good time."}'::jsonb, null, 'A2', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored')
on conflict (id) do update set
  v = excluded.v, data = excluded.data, topic_id = excluded.topic_id,
  level = excluded.level, pattern_key = excluded.pattern_key,
  lemmas = excluded.lemmas, tags = excluded.tags, status = excluded.status
where public.pieces.owner = 'repo' and not public.pieces.hand_edited;

-- Rows edited by hand are left as they are, and said here.
do $$
declare
  r record;
begin
  for r in select id from public.pieces where id = any(array['hallo.article.1', 'hallo.gap.1', 'cafe.article.1', 'cafe.gap.1', 'woher.article.1', 'woher.gap.1', 'zahlen.article.1', 'zahlen.gap.1', 'baecker.gap.1', 'baecker.article.1', 'baecker.build.1', 'baecker.gap.2', 'baecker.article.2', 'baecker.build.2', 'supermarkt.gap.1', 'supermarkt.article.1', 'supermarkt.build.1', 'supermarkt.gap.2', 'supermarkt.article.2', 'supermarkt.build.2', 'wochenende.article.1', 'wochenende.gap.1', 'wochenende.build.1', 'wochenende.gap.2', 'wochenende.article.2', 'wochenende.build.2', 'familie.gap.1', 'familie.article.1', 'familie.build.1', 'familie.gap.2', 'familie.article.2', 'familie.build.2', 'arzt.gap.1', 'arzt.article.1', 'arzt.build.1', 'arzt.gap.2', 'arzt.article.2', 'arzt.build.2', 'arzt.gap.3', 'bahnhof.gap.1', 'bahnhof.article.1', 'bahnhof.build.1', 'bahnhof.gap.2', 'bahnhof.article.2', 'bahnhof.build.2', 'bahnhof.gap.3', 'wohnung.gap.1', 'wohnung.article.1', 'wohnung.build.1', 'wohnung.gap.2', 'wohnung.article.2', 'wohnung.build.2', 'wohnung.gap.3', 'telefon.gap.1', 'telefon.article.1', 'telefon.build.1', 'telefon.gap.2', 'telefon.article.2', 'telefon.build.2', 'telefon.gap.3']::text[])
      and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the piece % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.id;
  end loop;
  for r in select id from public.topics where id = any('{}'::text[])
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
