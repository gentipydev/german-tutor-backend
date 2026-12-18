-- Grammatik in the piece catalog, part 2 of 2: the 26 grammar cards become
-- rows (2026-12-18).
--
-- Until now the cards lived in the backend's code (app/grammar/content.json).
-- Each becomes a row of `grammar_cards` (its pattern key, its two rules; owner
-- `repo`, published) and its pieces in order (`grammar_card_pieces`):
--   * its 2 examples as `grammar.example` pieces, its 3 or 4 exercises as
--     `gap`, `build` and `choice` pieces: 52 + 104 = 156 pieces, all free,
--     at the level their pattern counts from, with `pattern_key` set;
--   * ids `grammar.<pattern key>.<type>.<n>` (n counts that type within the
--     card, from 1): `grammar.word_order.verb_second.grammar.example.1`;
--   * every text exactly as it was: what GET /v1/content/grammar serves an
--     app that sends no `X-Pieces` stays the same, byte for byte.
-- Learners' marks (`g:<pattern>`) and the brain's tables refer to the pattern
-- key, which is the card's primary key and doesn't change. No learner table is
-- touched.
--
-- Push it AFTER part 1 (20261218110000) and BEFORE the backend that reads the
-- cards from the database; the backend of before doesn't read these tables.
--
-- Written by scripts/pieces.py seed from content/grammar/ (the rows are live
-- at once: they were checked when this was written).
--
-- Way back (ask first; cards and their pieces made in the dashboard since
-- stay, the repo's go):
--   delete from public.grammar_card_pieces g using public.grammar_cards c
--     where g.pattern_key = c.pattern_key and c.owner = 'repo';
--   delete from public.grammar_cards where owner = 'repo';
--   delete from public.pieces where owner = 'repo' and id like 'grammar.%'
--     and not exists (select 1 from public.topic_pieces t where t.piece_id = pieces.id)
--     and not exists (select 1 from public.grammar_card_pieces g where g.piece_id = pieces.id);
--   delete from supabase_migrations.schema_migrations where version = '20261218110100';

-- seed: written by scripts/pieces.py seed from content/; edit those, not this
select set_config('app.pieces_seed', 'on', false);
select set_config('app.pieces_catalog', 'af8be89e48a998b9.779ca187.e41864', false);

insert into public.pieces
  (id, type, v, data, topic_id, level, pattern_key, lemmas, tags, status, owner, origin)
values
  ('grammar.word_order.verb_second.grammar.example.1', 'grammar.example', 1, '{"de": "Heute gehe ich ins Kino.", "en": "Today I''m going to the cinema.", "motion": "move", "focus": ["gehe"], "from": 2}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_second.grammar.example.2', 'grammar.example', 1, '{"de": "Am Samstag arbeite ich nicht.", "en": "I''m not working on Saturday.", "motion": "move", "focus": ["arbeite"], "from": 3}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_second.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Morgen fahre ich nach Berlin.", "Morgen ich fahre nach Berlin.", "Morgen nach Berlin ich fahre."], "en": "Tomorrow I''m going to Berlin."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_second.build.1', 'build', 1, '{"sentence": "___ ___ ___ Fußball.", "tiles": ["Am Sonntag", "spielen", "wir"], "en": "On Sunday we play football."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_second.build.2', 'build', 1, '{"sentence": "___ ___ ___ einen Kaffee.", "tiles": ["Heute", "trinke", "ich"], "en": "Today I''m having a coffee."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_second.choice.2', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Jetzt habe ich Zeit.", "Jetzt ich habe Zeit.", "Jetzt Zeit ich habe."], "en": "Now I have time."}'::jsonb, null, 'A1', 'word_order.verb_second', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.grammar.example.1', 'grammar.example', 1, '{"de": "Ich kann heute nicht kommen.", "en": "I can''t come today.", "motion": "move", "focus": ["kommen"], "from": 2}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.grammar.example.2', 'grammar.example', 1, '{"de": "Wir haben gestern Pizza gegessen.", "en": "We had pizza yesterday.", "motion": "move", "focus": ["gegessen"], "from": 2}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.build.1', 'build', 1, '{"sentence": "Ich ___ ___ ___.", "tiles": ["muss", "heute", "arbeiten"], "en": "I have to work today."}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Er will morgen Tennis spielen.", "Er will spielen morgen Tennis.", "Er spielen will morgen Tennis."], "en": "He wants to play tennis tomorrow."}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.gap.1', 'gap', 1, '{"sentence": "Ich habe das Buch schon ___.", "options": ["gelesen", "lesen", "lese"], "en": "I''ve already read the book."}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.second_verb_end.build.2', 'build', 1, '{"sentence": "Wir ___ ___ ___ ___.", "tiles": ["können", "am Abend", "ins Kino", "gehen"], "en": "We can go to the cinema in the evening."}'::jsonb, null, 'A1', 'word_order.second_verb_end', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.grammar.example.1', 'grammar.example', 1, '{"de": "Kommst du morgen?", "en": "Are you coming tomorrow?", "motion": "move", "focus": ["Kommst"], "from": 1}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.grammar.example.2', 'grammar.example', 1, '{"de": "Wo wohnst du?", "en": "Where do you live?", "motion": "light", "focus": ["Wo", "wohnst"]}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.choice.1', 'choice', 1, '{"prompt": "Welche Frage ist richtig?", "options": ["Sprichst du Deutsch?", "Du Deutsch sprichst?", "Deutsch du sprichst?"], "en": "Do you speak German?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.build.1', 'build', 1, '{"sentence": "___ ___ ___?", "tiles": ["Wann", "beginnt", "der Kurs"], "en": "When does the course start?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.build.2', 'build', 1, '{"sentence": "___ ___ ___ ___?", "tiles": ["Wie", "heißt", "deine", "Schwester"], "en": "What''s your sister''s name?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.question.choice.2', 'choice', 1, '{"prompt": "Welche Frage ist richtig?", "options": ["Woher kommen Sie?", "Woher Sie kommen?", "Kommen woher Sie?"], "en": "Where are you from?"}'::jsonb, null, 'A1', 'word_order.question', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.grammar.example.1', 'grammar.example', 1, '{"de": "Ich rufe dich morgen an.", "en": "I''ll call you tomorrow.", "motion": "move", "focus": ["an"], "from": 2}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.grammar.example.2', 'grammar.example', 1, '{"de": "Wir kaufen am Samstag ein.", "en": "We do the shopping on Saturday.", "motion": "move", "focus": ["ein"], "from": 2}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.build.1', 'build', 1, '{"sentence": "Ich ___ um sieben Uhr ___.", "tiles": ["stehe", "auf"], "en": "I get up at seven."}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Wann kommst du an?", "Wann ankommst du?", "Wann kommst an du?"], "en": "When do you arrive?"}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.choice.2', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich kaufe heute ein.", "Ich einkaufe heute.", "Ich kaufe ein heute."], "en": "I''m doing the shopping today."}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.separable.prefix.build.2', 'build', 1, '{"sentence": "___ ___ bitte heute ___.", "tiles": ["Ruf", "mich", "an"], "en": "Please call me today."}'::jsonb, null, 'A1', 'separable.prefix', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.grammar.example.1', 'grammar.example', 1, '{"de": "Ich bin nach Hause gegangen.", "en": "I went home.", "motion": "light", "focus": ["bin", "gegangen"]}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.grammar.example.2', 'grammar.example', 1, '{"de": "Ich habe einen Film gesehen.", "en": "I watched a film.", "motion": "light", "focus": ["habe", "gesehen"]}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.gap.1', 'gap', 1, '{"sentence": "Wir ___ mit dem Zug gefahren.", "options": ["sind", "haben", "hat"], "en": "We went by train."}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.gap.2', 'gap', 1, '{"sentence": "Ich ___ einen Kaffee getrunken.", "options": ["habe", "bin", "ist"], "en": "I drank a coffee."}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.gap.3', 'gap', 1, '{"sentence": "Sie ___ gestern nach Berlin gekommen.", "options": ["ist", "hat", "haben"], "en": "She came to Berlin yesterday."}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.perfekt_auxiliary.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Er ist spät aufgestanden.", "Er hat spät aufgestanden.", "Er ist spät aufgestehen."], "en": "He got up late."}'::jsonb, null, 'A1', 'tense.perfekt_auxiliary', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.grammar.example.1', 'grammar.example', 1, '{"de": "Ich habe eine Pizza gemacht.", "en": "I made a pizza.", "motion": "light", "focus": ["[ge]mach[t]"]}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.grammar.example.2', 'grammar.example', 1, '{"de": "Wir haben im Supermarkt eingekauft.", "en": "We shopped at the supermarket.", "motion": "light", "focus": ["ein[ge]kauf[t]"]}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.gap.1', 'gap', 1, '{"sentence": "Ich habe gestern lange ___.", "options": ["geschlafen", "schlafen", "geschlaft"], "en": "I slept in yesterday."}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.gap.2', 'gap', 1, '{"sentence": "Hast du schon ___?", "options": ["eingekauft", "geeinkauft", "einkauft"], "en": "Have you done the shopping yet?"}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.gap.3', 'gap', 1, '{"sentence": "Er hat mit seiner Mutter ___.", "options": ["telefoniert", "getelefoniert", "telefonieren"], "en": "He spoke to his mother on the phone."}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.participle.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich habe dich angerufen.", "Ich habe dich geanrufen.", "Ich habe dich angeruft."], "en": "I called you."}'::jsonb, null, 'A1', 'tense.participle', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.grammar.example.1', 'grammar.example', 1, '{"de": "Ich wohne in Köln, du wohnst in Berlin.", "en": "I live in Cologne, you live in Berlin.", "motion": "light", "focus": ["wohn[e]", "wohn[st]"]}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.grammar.example.2', 'grammar.example', 1, '{"de": "Er spielt Gitarre, wir spielen Klavier.", "en": "He plays the guitar, we play the piano.", "motion": "light", "focus": ["spiel[t]", "spiel[en]"]}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.gap.1', 'gap', 1, '{"sentence": "Woher ___ du?", "options": ["kommst", "komme", "kommt"], "en": "Where are you from?"}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.gap.2', 'gap', 1, '{"sentence": "Wir ___ heute Abend.", "options": ["kochen", "kocht", "kochst"], "en": "We''re cooking tonight."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.gap.3', 'gap', 1, '{"sentence": "Meine Schwester ___ in einer Bank.", "options": ["arbeitet", "arbeite", "arbeiten"], "en": "My sister works in a bank."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.ending.gap.4', 'gap', 1, '{"sentence": "Ich ___ gern Tee.", "options": ["trinke", "trinkst", "trinkt"], "en": "I like tea."}'::jsonb, null, 'A1', 'conjugation.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.grammar.example.1', 'grammar.example', 1, '{"de": "Du fährst mit dem Bus.", "en": "You go by bus.", "motion": "light", "focus": ["f[ä]hrst"]}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.grammar.example.2', 'grammar.example', 1, '{"de": "Er liest ein Buch.", "en": "He''s reading a book.", "motion": "light", "focus": ["l[ie]st"]}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.gap.1', 'gap', 1, '{"sentence": "Mein Bruder ___ gern Pizza.", "options": ["isst", "esst", "essen"], "en": "My brother likes pizza."}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.gap.2', 'gap', 1, '{"sentence": "___ du Deutsch?", "options": ["Sprichst", "Sprechst", "Spricht"], "en": "Do you speak German?"}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.gap.3', 'gap', 1, '{"sentence": "Anna ___ jeden Tag die Zeitung.", "options": ["liest", "lest", "lese"], "en": "Anna reads the paper every day."}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.stem_change.gap.4', 'gap', 1, '{"sentence": "Wohin ___ du im Sommer?", "options": ["fährst", "fahrst", "fährt"], "en": "Where are you going in the summer?"}'::jsonb, null, 'A1', 'conjugation.stem_change', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.grammar.example.1', 'grammar.example', 1, '{"de": "Er kann gut schwimmen.", "en": "He can swim well.", "motion": "light", "focus": ["kann", "schwimmen"]}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.grammar.example.2', 'grammar.example', 1, '{"de": "Ich muss morgen früh aufstehen.", "en": "I have to get up early tomorrow.", "motion": "light", "focus": ["muss", "aufstehen"]}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.gap.1', 'gap', 1, '{"sentence": "Er ___ heute nicht kommen.", "options": ["kann", "kannt", "können"], "en": "He can''t come today."}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.gap.2', 'gap', 1, '{"sentence": "Ich möchte einen Kaffee ___.", "options": ["bestellen", "bestelle", "bestellt"], "en": "I''d like to order a coffee."}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.gap.3', 'gap', 1, '{"sentence": "___ du mir helfen?", "options": ["Kannst", "Kann", "Können"], "en": "Can you help me?"}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.conjugation.modal.build.1', 'build', 1, '{"sentence": "Wir ___ ___ ___.", "tiles": ["müssen", "jetzt", "gehen"], "en": "We have to go now."}'::jsonb, null, 'A1', 'conjugation.modal', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.grammar.example.1', 'grammar.example', 1, '{"de": "Der Tisch, die Lampe und das Buch sind neu.", "en": "The table, the lamp and the book are new.", "motion": "article", "focus": ["Der=der", "Tisch=der", "die=die", "Lampe=die", "das=das", "Buch=das"]}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.grammar.example.2', 'grammar.example', 1, '{"de": "Das Brot und der Käse sind lecker.", "en": "The bread and the cheese are tasty.", "motion": "article", "focus": ["Das=das", "Brot=das", "der=der", "Käse=der"]}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.gap.1', 'gap', 1, '{"sentence": "___ Kaffee ist heiß.", "options": ["Der", "Die", "Das"], "en": "The coffee is hot."}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.gap.2', 'gap', 1, '{"sentence": "___ Wohnung ist groß.", "options": ["Die", "Der", "Das"], "en": "The flat is big."}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.gap.3', 'gap', 1, '{"sentence": "___ Kind spielt im Garten.", "options": ["Das", "Der", "Die"], "en": "The child is playing in the garden."}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.gender.noun.gap.4', 'gap', 1, '{"sentence": "___ Stadt ist sehr schön.", "options": ["Die", "Der", "Das"], "en": "The town is very pretty."}'::jsonb, null, 'A1', 'gender.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.grammar.example.1', 'grammar.example', 1, '{"de": "Ich bin Lehrerin.", "en": "I''m a teacher.", "motion": "light", "focus": ["Lehrerin"]}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.grammar.example.2', 'grammar.example', 1, '{"de": "Ich habe einen Hund.", "en": "I have a dog.", "motion": "light", "focus": ["einen"]}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich spreche Deutsch.", "Ich spreche das Deutsch.", "Ich spreche ein Deutsch."], "en": "I speak German."}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.choice.2', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich suche eine Wohnung.", "Ich suche Wohnung.", "Ich suche einen Wohnung."], "en": "I''m looking for a flat."}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.choice.3', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich komme aus Spanien.", "Ich komme aus dem Spanien.", "Ich komme aus einem Spanien."], "en": "I''m from Spain."}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.article.missing_or_extra.choice.4', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Hast du ein Fahrrad?", "Hast du Fahrrad?", "Hast du einen Fahrrad?"], "en": "Do you have a bike?"}'::jsonb, null, 'A1', 'article.missing_or_extra', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.grammar.example.1', 'grammar.example', 1, '{"de": "Ich habe einen Bruder.", "en": "I have a brother.", "motion": "light", "focus": ["ein[en]"]}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.grammar.example.2', 'grammar.example', 1, '{"de": "Ich kaufe den Käse und die Milch.", "en": "I''m buying the cheese and the milk.", "motion": "light", "focus": ["d[en]"]}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.gap.1', 'gap', 1, '{"sentence": "Ich brauche ___ Löffel.", "options": ["einen", "ein", "eine"], "en": "I need a spoon."}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.gap.2', 'gap', 1, '{"sentence": "Wir sehen heute ___ Film.", "options": ["den", "der", "dem"], "en": "We''re watching the film today."}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.gap.3', 'gap', 1, '{"sentence": "Hast du ___ Schwester?", "options": ["eine", "einen", "ein"], "en": "Do you have a sister?"}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative.gap.4', 'gap', 1, '{"sentence": "Ich nehme ___ Brot.", "options": ["das", "den", "der"], "en": "I''ll take the bread."}'::jsonb, null, 'A1', 'case.accusative', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.grammar.example.1', 'grammar.example', 1, '{"de": "Ich fahre mit dem Bus.", "en": "I''m going by bus.", "motion": "light", "focus": ["mit", "d[em]"]}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.grammar.example.2', 'grammar.example', 1, '{"de": "Sie wohnt bei ihrer Mutter.", "en": "She lives with her mother.", "motion": "light", "focus": ["bei", "ihr[er]"]}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.gap.1', 'gap', 1, '{"sentence": "Ich komme aus ___ Türkei.", "options": ["der", "die", "dem"], "en": "I''m from Turkey."}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.gap.2', 'gap', 1, '{"sentence": "Ich spreche mit ___ Lehrer.", "options": ["dem", "den", "der"], "en": "I''m talking to the teacher."}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.gap.3', 'gap', 1, '{"sentence": "Das Geschenk ist von ___ Freundin.", "options": ["meiner", "meine", "meinen"], "en": "The present is from my friend."}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_preposition.gap.4', 'gap', 1, '{"sentence": "Er fährt mit ___ Fahrrad zur Arbeit.", "options": ["dem", "das", "den"], "en": "He cycles to work."}'::jsonb, null, 'A1', 'case.dative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.grammar.example.1', 'grammar.example', 1, '{"de": "Wir haben zwei Kinder und drei Katzen.", "en": "We have two children and three cats.", "motion": "light", "focus": ["Kind[er]", "Katze[n]"]}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.grammar.example.2', 'grammar.example', 1, '{"de": "Im Garten stehen zwei Bäume.", "en": "There are two trees in the garden.", "motion": "light", "focus": ["B[ä]um[e]"]}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.gap.1', 'gap', 1, '{"sentence": "Ich kaufe drei ___.", "options": ["Äpfel", "Apfels", "Apfeln"], "en": "I''m buying three apples."}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.gap.2', 'gap', 1, '{"sentence": "Die ___ spielen im Park.", "options": ["Kinder", "Kinds", "Kinden"], "en": "The children are playing in the park."}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.gap.3', 'gap', 1, '{"sentence": "Wir haben zwei ___.", "options": ["Autos", "Auto", "Autoen"], "en": "We have two cars."}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.plural.noun.choice.1', 'choice', 1, '{"prompt": "Welcher Plural ist richtig?", "options": ["die Bücher", "die Buchs", "die Bücheren"], "en": "the books"}'::jsonb, null, 'A1', 'plural.noun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.grammar.example.1', 'grammar.example', 1, '{"de": "Am Montag gehe ich um acht Uhr nach Hause.", "en": "On Monday I go home at eight.", "motion": "light", "focus": ["Am", "um", "nach"]}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.grammar.example.2', 'grammar.example', 1, '{"de": "Im Mai bin ich zu Hause.", "en": "In May I''m at home.", "motion": "light", "focus": ["Im", "zu"]}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.gap.1', 'gap', 1, '{"sentence": "Der Kurs beginnt ___ neun Uhr.", "options": ["um", "am", "im"], "en": "The course starts at nine."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.gap.2', 'gap', 1, '{"sentence": "___ Sonntag schlafe ich lange.", "options": ["Am", "Um", "Im"], "en": "On Sundays I sleep in."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.gap.3', 'gap', 1, '{"sentence": "Ich gehe jetzt ___ Hause.", "options": ["nach", "zu", "in"], "en": "I''m going home now."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.preposition.choice.gap.4', 'gap', 1, '{"sentence": "Mein Geburtstag ist ___ Juli.", "options": ["im", "am", "um"], "en": "My birthday is in July."}'::jsonb, null, 'A1', 'preposition.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.grammar.example.1', 'grammar.example', 1, '{"de": "Ich habe kein Auto.", "en": "I don''t have a car.", "motion": "light", "focus": ["kein"]}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.grammar.example.2', 'grammar.example', 1, '{"de": "Ich komme heute nicht.", "en": "I''m not coming today.", "motion": "light", "focus": ["nicht"]}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.gap.1', 'gap', 1, '{"sentence": "Ich habe ___ Zeit.", "options": ["keine", "nicht", "kein"], "en": "I have no time."}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.gap.2', 'gap', 1, '{"sentence": "Das ist ___ teuer.", "options": ["nicht", "kein", "keine"], "en": "That isn''t expensive."}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.gap.3', 'gap', 1, '{"sentence": "Wir haben ___ Kinder.", "options": ["keine", "nicht", "kein"], "en": "We don''t have any children."}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.negation.nicht_kein.gap.4', 'gap', 1, '{"sentence": "Er arbeitet heute ___.", "options": ["nicht", "kein", "keine"], "en": "He isn''t working today."}'::jsonb, null, 'A1', 'negation.nicht_kein', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.grammar.example.1', 'grammar.example', 1, '{"de": "Ich bekomme ein Geschenk.", "en": "I''m getting a present.", "motion": "light", "focus": ["bekomme"]}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.grammar.example.2', 'grammar.example', 1, '{"de": "Mein Chef ist nett.", "en": "My boss is nice.", "motion": "light", "focus": ["Chef"]}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.choice.1', 'choice', 1, '{"prompt": "„Ich bekomme einen Brief.“ heißt:", "options": ["I''m getting a letter.", "I''m becoming a letter.", "I''m writing a letter."]}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.choice.2', 'choice', 1, '{"prompt": "Was heißt „become“ auf Deutsch?", "options": ["werden", "bekommen", "kommen"], "en": "Which word means ''become''?"}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.gap.1', 'gap', 1, '{"sentence": "Ich möchte Arzt ___.", "options": ["werden", "bekommen", "kommen"], "en": "I''d like to become a doctor."}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.false_friend.choice.3', 'choice', 1, '{"prompt": "„Der Chef“ heißt:", "options": ["the boss", "the cook", "the waiter"]}'::jsonb, null, 'A1', 'word_choice.false_friend', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.grammar.example.1', 'grammar.example', 1, '{"de": "Mein Handy ist kaputt.", "en": "My phone is broken.", "motion": "light", "focus": ["Handy"]}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.grammar.example.2', 'grammar.example', 1, '{"de": "Die Rechnung, bitte!", "en": "The bill, please!", "motion": "light", "focus": ["Rechnung"]}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.gap.1', 'gap', 1, '{"sentence": "Ich habe morgen einen ___ beim Arzt.", "options": ["Termin", "Appointment", "Datum"], "en": "I have a doctor''s appointment tomorrow."}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.gap.2', 'gap', 1, '{"sentence": "Kann ich mit Karte ___?", "options": ["bezahlen", "payen", "geben"], "en": "Can I pay by card?"}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.gap.3', 'gap', 1, '{"sentence": "Im Sommer mache ich zwei Wochen ___.", "options": ["Urlaub", "Holiday", "Freizeit"], "en": "In the summer I''m taking two weeks off."}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_choice.other.choice.1', 'choice', 1, '{"prompt": "Was sagt man im Restaurant?", "options": ["Die Rechnung, bitte.", "Die Bill, bitte.", "Die Kasse, bitte."], "en": "The bill, please."}'::jsonb, null, 'A1', 'word_choice.other', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.grammar.example.1', 'grammar.example', 1, '{"de": "Ich bleibe zu Hause, weil ich müde bin.", "en": "I''m staying at home because I''m tired.", "motion": "move", "focus": ["bin"], "from": 6}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.grammar.example.2', 'grammar.example', 1, '{"de": "Ich weiß, dass er morgen kommt.", "en": "I know he''s coming tomorrow.", "motion": "move", "focus": ["kommt"], "from": 4}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.build.1', 'build', 1, '{"sentence": "Ich lerne Deutsch, weil ___ ___ ___ ___.", "tiles": ["ich", "in Berlin", "arbeiten", "möchte"], "en": "I''m learning German because I''d like to work in Berlin."}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ich glaube, dass sie krank ist.", "Ich glaube, dass sie ist krank.", "Ich glaube, dass ist sie krank."], "en": "I think she''s ill."}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.choice.2', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Ruf mich an, wenn du Zeit hast.", "Ruf mich an, wenn du hast Zeit.", "Ruf mich an, wenn hast du Zeit."], "en": "Call me when you have time."}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.word_order.verb_final.build.2', 'build', 1, '{"sentence": "Weißt du, ___ ___ ___ ___?", "tiles": ["ob", "der Laden", "geöffnet", "ist"], "en": "Do you know whether the shop is open?"}'::jsonb, null, 'A2', 'word_order.verb_final', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.grammar.example.1', 'grammar.example', 1, '{"de": "Gestern habe ich lange gearbeitet.", "en": "Yesterday I worked for a long time.", "motion": "light", "focus": ["Gestern", "habe", "gearbeitet"]}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.grammar.example.2', 'grammar.example', 1, '{"de": "Letztes Jahr war ich in Spanien.", "en": "Last year I was in Spain.", "motion": "light", "focus": ["Letztes", "Jahr", "war"]}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.choice.1', 'choice', 1, '{"prompt": "Was ist richtig?", "options": ["Gestern bin ich ins Kino gegangen.", "Gestern gehe ich ins Kino.", "Gestern werde ich ins Kino gehen."], "en": "Yesterday I went to the cinema."}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.gap.1', 'gap', 1, '{"sentence": "Letzte Woche ___ ich krank.", "options": ["war", "bin", "werde"], "en": "Last week I was ill."}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.gap.2', 'gap', 1, '{"sentence": "Am Wochenende ___ wir einen Ausflug gemacht.", "options": ["haben", "machen", "werden"], "en": "At the weekend we went on a trip."}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.tense.choice.gap.3', 'gap', 1, '{"sentence": "Als Kind ___ ich einen Hund.", "options": ["hatte", "habe", "hätte"], "en": "As a child I had a dog."}'::jsonb, null, 'A2', 'tense.choice', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.grammar.example.1', 'grammar.example', 1, '{"de": "Das Geschenk ist für meinen Vater.", "en": "The present is for my father.", "motion": "light", "focus": ["für", "mein[en]"]}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.grammar.example.2', 'grammar.example', 1, '{"de": "Wir gehen durch den Park.", "en": "We''re walking through the park.", "motion": "light", "focus": ["durch", "d[en]"]}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.gap.1', 'gap', 1, '{"sentence": "Ich gehe nie ohne ___ Handy aus dem Haus.", "options": ["mein", "meinem", "meinen"], "en": "I never leave the house without my phone."}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.gap.2', 'gap', 1, '{"sentence": "Danke für ___ Hilfe!", "options": ["deine", "deiner", "deinen"], "en": "Thanks for your help!"}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.gap.3', 'gap', 1, '{"sentence": "Das ist ein Brief für ___ Lehrer.", "options": ["den", "dem", "der"], "en": "This is a letter for the teacher."}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.accusative_preposition.gap.4', 'gap', 1, '{"sentence": "Der Bus fährt durch ___ Stadt.", "options": ["die", "der", "den"], "en": "The bus goes through the town."}'::jsonb, null, 'A2', 'case.accusative_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.grammar.example.1', 'grammar.example', 1, '{"de": "Ich gehe in die Stadt.", "en": "I''m going into town.", "motion": "light", "focus": ["in", "d[ie]"]}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.grammar.example.2', 'grammar.example', 1, '{"de": "Ich bin in der Stadt.", "en": "I''m in town.", "motion": "light", "focus": ["in", "d[er]"]}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.gap.1', 'gap', 1, '{"sentence": "Ich lege das Buch auf ___ Tisch.", "options": ["den", "dem", "der"], "en": "I''m putting the book on the table."}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.gap.2', 'gap', 1, '{"sentence": "Das Buch liegt auf ___ Tisch.", "options": ["dem", "den", "der"], "en": "The book is on the table."}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.gap.3', 'gap', 1, '{"sentence": "Wir gehen heute in ___ Park.", "options": ["den", "dem", "der"], "en": "We''re going to the park today."}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.two_way_preposition.gap.4', 'gap', 1, '{"sentence": "Die Katze schläft unter ___ Bett.", "options": ["dem", "das", "den"], "en": "The cat is sleeping under the bed."}'::jsonb, null, 'A2', 'case.two_way_preposition', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.grammar.example.1', 'grammar.example', 1, '{"de": "Ich helfe dir gern.", "en": "I''m happy to help you.", "motion": "light", "focus": ["helfe", "dir"]}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.grammar.example.2', 'grammar.example', 1, '{"de": "Das Kleid gefällt meiner Schwester.", "en": "My sister likes the dress.", "motion": "light", "focus": ["gefällt", "mein[er]"]}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.gap.1', 'gap', 1, '{"sentence": "Kannst du ___ helfen?", "options": ["mir", "mich", "ich"], "en": "Can you help me?"}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.gap.2', 'gap', 1, '{"sentence": "Das Auto gehört ___ Vater.", "options": ["meinem", "meinen", "mein"], "en": "The car belongs to my father."}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.gap.3', 'gap', 1, '{"sentence": "Ich danke ___ für die Einladung.", "options": ["Ihnen", "Sie", "Ihr"], "en": "Thank you for the invitation."}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.dative_verb.gap.4', 'gap', 1, '{"sentence": "Wie gefällt ___ die Wohnung?", "options": ["dir", "dich", "du"], "en": "How do you like the flat?"}'::jsonb, null, 'A2', 'case.dative_verb', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.grammar.example.1', 'grammar.example', 1, '{"de": "Er ruft mich an.", "en": "He''s calling me.", "motion": "light", "focus": ["mich"]}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.grammar.example.2', 'grammar.example', 1, '{"de": "Er gibt mir das Buch.", "en": "He''s giving me the book.", "motion": "light", "focus": ["mir"]}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.gap.1', 'gap', 1, '{"sentence": "Ich sehe ___ morgen.", "options": ["dich", "dir", "du"], "en": "I''ll see you tomorrow."}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.gap.2', 'gap', 1, '{"sentence": "Kommst du mit ___?", "options": ["mir", "mich", "ich"], "en": "Are you coming with me?"}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.gap.3', 'gap', 1, '{"sentence": "Ich kenne ___ nicht.", "options": ["ihn", "ihm", "er"], "en": "I don''t know him."}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.case.pronoun.gap.4', 'gap', 1, '{"sentence": "Kannst du ___ das Salz geben?", "options": ["mir", "mich", "ich"], "en": "Can you pass me the salt?"}'::jsonb, null, 'A2', 'case.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.grammar.example.1', 'grammar.example', 1, '{"de": "Das ist ein neuer Tisch.", "en": "This is a new table.", "motion": "light", "focus": ["neu[er]"]}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.grammar.example.2', 'grammar.example', 1, '{"de": "Ich wohne in einer großen Wohnung.", "en": "I live in a big flat.", "motion": "light", "focus": ["groß[en]"]}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.gap.1', 'gap', 1, '{"sentence": "Das ist ein ___ Auto.", "options": ["neues", "neuer", "neuen"], "en": "That''s a new car."}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.gap.2', 'gap', 1, '{"sentence": "Ich trinke gern ___ Kaffee.", "options": ["schwarzen", "schwarzer", "schwarzes"], "en": "I like black coffee."}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.gap.3', 'gap', 1, '{"sentence": "Die ___ Frau ist meine Lehrerin.", "options": ["junge", "jungen", "junger"], "en": "The young woman is my teacher."}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.adjective.ending.gap.4', 'gap', 1, '{"sentence": "Er hat einen ___ Hund.", "options": ["kleinen", "kleiner", "kleines"], "en": "He has a small dog."}'::jsonb, null, 'A2', 'adjective.ending', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.grammar.example.1', 'grammar.example', 1, '{"de": "Ich freue mich auf das Wochenende.", "en": "I''m looking forward to the weekend.", "motion": "light", "focus": ["mich"]}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.grammar.example.2', 'grammar.example', 1, '{"de": "Wir treffen uns um acht.", "en": "We''re meeting at eight.", "motion": "light", "focus": ["uns"]}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.gap.1', 'gap', 1, '{"sentence": "Setz ___ bitte!", "options": ["dich", "dir", "sich"], "en": "Please sit down!"}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.gap.2', 'gap', 1, '{"sentence": "Er freut ___ über das Geschenk.", "options": ["sich", "ihn", "ihm"], "en": "He''s pleased with the present."}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.gap.3', 'gap', 1, '{"sentence": "Wir treffen ___ vor dem Kino.", "options": ["uns", "sich", "unser"], "en": "We''re meeting outside the cinema."}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored'),
  ('grammar.reflexive.pronoun.gap.4', 'gap', 1, '{"sentence": "Freust du ___ auf den Urlaub?", "options": ["dich", "dir", "sich"], "en": "Are you looking forward to the holiday?"}'::jsonb, null, 'A2', 'reflexive.pronoun', '{}'::text[], '{}'::text[], 'published', 'repo', 'authored')
on conflict (id) do update set
  v = excluded.v, data = excluded.data, topic_id = excluded.topic_id,
  level = excluded.level, pattern_key = excluded.pattern_key,
  lemmas = excluded.lemmas, tags = excluded.tags, status = excluded.status
where public.pieces.owner = 'repo' and not public.pieces.hand_edited;

update public.grammar_cards set position = position + 10000
where pattern_key in ('word_order.verb_second', 'word_order.second_verb_end', 'word_order.question', 'separable.prefix', 'tense.perfekt_auxiliary', 'tense.participle', 'conjugation.ending', 'conjugation.stem_change', 'conjugation.modal', 'gender.noun', 'article.missing_or_extra', 'case.accusative', 'case.dative_preposition', 'plural.noun', 'preposition.choice', 'negation.nicht_kein', 'word_choice.false_friend', 'word_choice.other', 'word_order.verb_final', 'tense.choice', 'case.accusative_preposition', 'case.two_way_preposition', 'case.dative_verb', 'case.pronoun', 'adjective.ending', 'reflexive.pronoun') and owner = 'repo' and not hand_edited;

insert into public.grammar_cards
  (pattern_key, position, rule_de, rule_en, status, owner)
values
  ('word_order.verb_second', 0, 'Im Hauptsatz steht das Verb an Position 2. Davor steht genau ein Teil: das Subjekt, eine Zeit oder ein Ort.', 'In a main clause the verb comes second. Exactly one part comes before it: the subject, a time or a place.', 'published', 'repo'),
  ('word_order.second_verb_end', 1, 'Mit zwei Verben steht das zweite am Ende: der Infinitiv nach können, müssen oder wollen, das Partizip im Perfekt.', 'With two verbs, the second goes to the end: the infinitive after können, müssen or wollen, the participle in the Perfekt.', 'published', 'repo'),
  ('word_order.question', 2, 'Eine Ja/Nein-Frage beginnt mit dem Verb. In einer W-Frage steht das Verb an Position 2, direkt nach dem Fragewort.', 'A yes/no question starts with the verb. In a W-question the verb comes second, right after the question word.', 'published', 'repo'),
  ('separable.prefix', 3, 'Bei Verben wie anrufen, einkaufen oder aufstehen geht die Vorsilbe ans Ende des Satzes: Ich rufe dich an.', 'With verbs like anrufen, einkaufen or aufstehen, the prefix goes to the end of the sentence: Ich rufe dich an.', 'published', 'repo'),
  ('tense.perfekt_auxiliary', 4, 'Perfekt = haben oder sein + Partizip. Verben der Bewegung und der Veränderung (gehen, fahren, kommen) nehmen sein, fast alle anderen haben.', 'Perfekt = haben or sein + participle. Verbs of movement or change (gehen, fahren, kommen) take sein; almost all others take haben.', 'published', 'repo'),
  ('tense.participle', 5, 'Das Partizip hat meist ge- vorne: gemacht, gegessen. Bei trennbaren Verben steht ge- in der Mitte: eingekauft. Verben auf -ieren haben kein ge-: telefoniert.', 'The participle usually starts with ge-: gemacht, gegessen. In separable verbs ge- goes in the middle: eingekauft. Verbs in -ieren have no ge-: telefoniert.', 'published', 'repo'),
  ('conjugation.ending', 6, 'Die Endung des Verbs passt zur Person: ich gehe, du gehst, er geht, wir gehen, ihr geht, sie gehen.', 'The verb''s ending matches the person: ich gehe, du gehst, er geht, wir gehen, ihr geht, sie gehen.', 'published', 'repo'),
  ('conjugation.stem_change', 7, 'Manche Verben ändern bei du und er/sie/es den Vokal: fahren – du fährst, lesen – er liest, essen – sie isst.', 'Some verbs change their vowel with du and er/sie/es: fahren – du fährst, lesen – er liest, essen – sie isst.', 'published', 'repo'),
  ('conjugation.modal', 8, 'Modalverben wie können, müssen und wollen haben bei ich und er/sie/es dieselbe Form, ohne -t: ich kann, er kann. Das zweite Verb steht als Infinitiv am Ende.', 'Modal verbs like können, müssen and wollen have the same form for ich and er/sie/es, without -t: ich kann, er kann. The second verb goes to the end, unchanged.', 'published', 'repo'),
  ('gender.noun', 9, 'Jedes Nomen hat ein Genus: der, die oder das. Am besten lernt man jedes Nomen mit seinem Artikel.', 'Every noun has a gender: der, die or das. It''s best to learn each noun with its article.', 'published', 'repo'),
  ('article.missing_or_extra', 10, 'Ein Nomen im Singular braucht meist einen Artikel: Ich habe einen Hund. Ohne Artikel stehen Berufe, Sprachen und die meisten Länder: Ich bin Lehrerin. Ich spreche Deutsch.', 'A singular noun usually needs an article: Ich habe einen Hund. Jobs, languages and most countries go without: Ich bin Lehrerin. Ich spreche Deutsch.', 'published', 'repo'),
  ('case.accusative', 11, 'Das Objekt nach Verben wie haben, brauchen oder sehen steht im Akkusativ. Nur bei der-Wörtern ändert sich etwas: Aus der wird den, aus ein wird einen.', 'The object after verbs like haben, brauchen or sehen is in the accusative. Only der-words change: der becomes den, ein becomes einen.', 'published', 'repo'),
  ('case.dative_preposition', 12, 'Nach mit, bei, von, zu, aus, nach und seit kommt immer der Dativ: Aus der und das wird dem, aus die wird der.', 'After mit, bei, von, zu, aus, nach and seit always comes the dative: der and das become dem, die becomes der.', 'published', 'repo'),
  ('plural.noun', 13, 'Im Plural heißt der Artikel immer die. Die Endung ist verschieden: -e, -en, -er, -s oder keine, oft mit Umlaut. Am besten lernt man den Plural gleich mit.', 'In the plural the article is always die. The ending varies: -e, -en, -er, -s or none, often with an umlaut. Best learn the plural with the word.', 'published', 'repo'),
  ('preposition.choice', 14, 'Manche Präpositionen lernt man am besten als feste Wendung: am Montag, um acht Uhr, im Mai, nach Hause, zu Hause.', 'Some prepositions are best learned as fixed phrases: am Montag, um acht Uhr, im Mai, nach Hause, zu Hause.', 'published', 'repo'),
  ('negation.nicht_kein', 15, 'kein verneint ein Nomen mit ein oder ohne Artikel: Ich habe kein Auto. Alles andere verneint nicht: Ich komme nicht.', 'kein negates a noun with ein or without an article: Ich habe kein Auto. Everything else is negated with nicht: Ich komme nicht.', 'published', 'repo'),
  ('word_choice.false_friend', 16, 'Manche deutschen Wörter sehen englisch aus, bedeuten aber etwas anderes: bekommen heißt „get“, nicht „become“. Chef heißt „boss“, nicht „chef“.', 'Some German words look English but mean something else: bekommen means ''get'', not ''become''. Chef means ''boss'', not ''chef''.', 'published', 'repo'),
  ('word_choice.other', 17, 'Für viele Dinge gibt es ein übliches deutsches Wort; ein englisches versteht nicht jeder. Nützlich: das Handy, der Termin, die Rechnung.', 'Many things have a usual German word; not everyone understands the English one. Useful: das Handy (mobile), der Termin (appointment), die Rechnung (bill).', 'published', 'repo'),
  ('word_order.verb_final', 18, 'Nach weil, dass, wenn und ob steht das Verb am Ende des Satzteils: Ich bleibe zu Hause, weil ich müde bin.', 'After weil, dass, wenn and ob the verb goes to the end of the clause: Ich bleibe zu Hause, weil ich müde bin.', 'published', 'repo'),
  ('tense.choice', 19, 'Was vorbei ist, erzählt man im Gespräch meist im Perfekt: Gestern habe ich gearbeitet. Bei sein und haben nimmt man oft das Präteritum: ich war, ich hatte.', 'In conversation, what''s past is mostly told in the Perfekt: Gestern habe ich gearbeitet. With sein and haben the Präteritum is common: ich war, ich hatte.', 'published', 'repo'),
  ('case.accusative_preposition', 20, 'Nach für, durch, ohne, gegen und um kommt immer der Akkusativ: für den Bruder, ohne einen Schirm.', 'After für, durch, ohne, gegen and um always comes the accusative: für den Bruder, ohne einen Schirm.', 'published', 'repo'),
  ('case.two_way_preposition', 21, 'Nach in, an, auf, unter, über, vor, hinter, neben und zwischen fragt man: Wohin? Dann kommt der Akkusativ. Wo? Dann kommt der Dativ.', 'After in, an, auf, unter, über, vor, hinter, neben and zwischen, ask: where to? Then comes the accusative. Where? Then comes the dative.', 'published', 'repo'),
  ('case.dative_verb', 22, 'helfen, danken, gefallen, gehören und antworten brauchen den Dativ: Ich helfe dir. Das gefällt mir.', 'helfen, danken, gefallen, gehören and antworten take the dative: Ich helfe dir. Das gefällt mir.', 'published', 'repo'),
  ('case.pronoun', 23, 'Akkusativ: mich, dich, ihn. Dativ: mir, dir, ihm. Das Verb oder die Präposition entscheidet: Er sieht mich. Er hilft mir.', 'Accusative: mich, dich, ihn. Dative: mir, dir, ihm. The verb or the preposition decides: Er sieht mich. Er hilft mir.', 'published', 'repo'),
  ('adjective.ending', 24, 'Vor dem Nomen hat das Adjektiv eine Endung. Nach der, die, das meist -e: der neue Tisch. Nach ein zeigt die Endung das Genus: ein neuer Tisch, ein neues Auto.', 'Before a noun the adjective has an ending. After der/die/das it''s mostly -e: der neue Tisch. After ein the ending shows the gender: ein neuer Tisch, ein neues Auto.', 'published', 'repo'),
  ('reflexive.pronoun', 25, 'Bei Verben wie sich freuen, sich setzen und sich treffen gehört ein Pronomen dazu: ich freue mich, du freust dich, er freut sich.', 'Verbs like sich freuen, sich setzen and sich treffen come with a pronoun: ich freue mich, du freust dich, er freut sich.', 'published', 'repo')
on conflict (pattern_key) do update set
  position = excluded.position, rule_de = excluded.rule_de,
  rule_en = excluded.rule_en, status = excluded.status
where public.grammar_cards.owner = 'repo' and not public.grammar_cards.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_order.verb_second' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_order.verb_second', 0, 'grammar.word_order.verb_second.grammar.example.1', 'example'),
    ('word_order.verb_second', 1, 'grammar.word_order.verb_second.grammar.example.2', 'example'),
    ('word_order.verb_second', 2, 'grammar.word_order.verb_second.choice.1', 'exercise'),
    ('word_order.verb_second', 3, 'grammar.word_order.verb_second.build.1', 'exercise'),
    ('word_order.verb_second', 4, 'grammar.word_order.verb_second.build.2', 'exercise'),
    ('word_order.verb_second', 5, 'grammar.word_order.verb_second.choice.2', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_order.second_verb_end' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_order.second_verb_end', 0, 'grammar.word_order.second_verb_end.grammar.example.1', 'example'),
    ('word_order.second_verb_end', 1, 'grammar.word_order.second_verb_end.grammar.example.2', 'example'),
    ('word_order.second_verb_end', 2, 'grammar.word_order.second_verb_end.build.1', 'exercise'),
    ('word_order.second_verb_end', 3, 'grammar.word_order.second_verb_end.choice.1', 'exercise'),
    ('word_order.second_verb_end', 4, 'grammar.word_order.second_verb_end.gap.1', 'exercise'),
    ('word_order.second_verb_end', 5, 'grammar.word_order.second_verb_end.build.2', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_order.question' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_order.question', 0, 'grammar.word_order.question.grammar.example.1', 'example'),
    ('word_order.question', 1, 'grammar.word_order.question.grammar.example.2', 'example'),
    ('word_order.question', 2, 'grammar.word_order.question.choice.1', 'exercise'),
    ('word_order.question', 3, 'grammar.word_order.question.build.1', 'exercise'),
    ('word_order.question', 4, 'grammar.word_order.question.build.2', 'exercise'),
    ('word_order.question', 5, 'grammar.word_order.question.choice.2', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'separable.prefix' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('separable.prefix', 0, 'grammar.separable.prefix.grammar.example.1', 'example'),
    ('separable.prefix', 1, 'grammar.separable.prefix.grammar.example.2', 'example'),
    ('separable.prefix', 2, 'grammar.separable.prefix.build.1', 'exercise'),
    ('separable.prefix', 3, 'grammar.separable.prefix.choice.1', 'exercise'),
    ('separable.prefix', 4, 'grammar.separable.prefix.choice.2', 'exercise'),
    ('separable.prefix', 5, 'grammar.separable.prefix.build.2', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'tense.perfekt_auxiliary' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('tense.perfekt_auxiliary', 0, 'grammar.tense.perfekt_auxiliary.grammar.example.1', 'example'),
    ('tense.perfekt_auxiliary', 1, 'grammar.tense.perfekt_auxiliary.grammar.example.2', 'example'),
    ('tense.perfekt_auxiliary', 2, 'grammar.tense.perfekt_auxiliary.gap.1', 'exercise'),
    ('tense.perfekt_auxiliary', 3, 'grammar.tense.perfekt_auxiliary.gap.2', 'exercise'),
    ('tense.perfekt_auxiliary', 4, 'grammar.tense.perfekt_auxiliary.gap.3', 'exercise'),
    ('tense.perfekt_auxiliary', 5, 'grammar.tense.perfekt_auxiliary.choice.1', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'tense.participle' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('tense.participle', 0, 'grammar.tense.participle.grammar.example.1', 'example'),
    ('tense.participle', 1, 'grammar.tense.participle.grammar.example.2', 'example'),
    ('tense.participle', 2, 'grammar.tense.participle.gap.1', 'exercise'),
    ('tense.participle', 3, 'grammar.tense.participle.gap.2', 'exercise'),
    ('tense.participle', 4, 'grammar.tense.participle.gap.3', 'exercise'),
    ('tense.participle', 5, 'grammar.tense.participle.choice.1', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'conjugation.ending' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('conjugation.ending', 0, 'grammar.conjugation.ending.grammar.example.1', 'example'),
    ('conjugation.ending', 1, 'grammar.conjugation.ending.grammar.example.2', 'example'),
    ('conjugation.ending', 2, 'grammar.conjugation.ending.gap.1', 'exercise'),
    ('conjugation.ending', 3, 'grammar.conjugation.ending.gap.2', 'exercise'),
    ('conjugation.ending', 4, 'grammar.conjugation.ending.gap.3', 'exercise'),
    ('conjugation.ending', 5, 'grammar.conjugation.ending.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'conjugation.stem_change' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('conjugation.stem_change', 0, 'grammar.conjugation.stem_change.grammar.example.1', 'example'),
    ('conjugation.stem_change', 1, 'grammar.conjugation.stem_change.grammar.example.2', 'example'),
    ('conjugation.stem_change', 2, 'grammar.conjugation.stem_change.gap.1', 'exercise'),
    ('conjugation.stem_change', 3, 'grammar.conjugation.stem_change.gap.2', 'exercise'),
    ('conjugation.stem_change', 4, 'grammar.conjugation.stem_change.gap.3', 'exercise'),
    ('conjugation.stem_change', 5, 'grammar.conjugation.stem_change.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'conjugation.modal' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('conjugation.modal', 0, 'grammar.conjugation.modal.grammar.example.1', 'example'),
    ('conjugation.modal', 1, 'grammar.conjugation.modal.grammar.example.2', 'example'),
    ('conjugation.modal', 2, 'grammar.conjugation.modal.gap.1', 'exercise'),
    ('conjugation.modal', 3, 'grammar.conjugation.modal.gap.2', 'exercise'),
    ('conjugation.modal', 4, 'grammar.conjugation.modal.gap.3', 'exercise'),
    ('conjugation.modal', 5, 'grammar.conjugation.modal.build.1', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'gender.noun' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('gender.noun', 0, 'grammar.gender.noun.grammar.example.1', 'example'),
    ('gender.noun', 1, 'grammar.gender.noun.grammar.example.2', 'example'),
    ('gender.noun', 2, 'grammar.gender.noun.gap.1', 'exercise'),
    ('gender.noun', 3, 'grammar.gender.noun.gap.2', 'exercise'),
    ('gender.noun', 4, 'grammar.gender.noun.gap.3', 'exercise'),
    ('gender.noun', 5, 'grammar.gender.noun.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'article.missing_or_extra' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('article.missing_or_extra', 0, 'grammar.article.missing_or_extra.grammar.example.1', 'example'),
    ('article.missing_or_extra', 1, 'grammar.article.missing_or_extra.grammar.example.2', 'example'),
    ('article.missing_or_extra', 2, 'grammar.article.missing_or_extra.choice.1', 'exercise'),
    ('article.missing_or_extra', 3, 'grammar.article.missing_or_extra.choice.2', 'exercise'),
    ('article.missing_or_extra', 4, 'grammar.article.missing_or_extra.choice.3', 'exercise'),
    ('article.missing_or_extra', 5, 'grammar.article.missing_or_extra.choice.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.accusative' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.accusative', 0, 'grammar.case.accusative.grammar.example.1', 'example'),
    ('case.accusative', 1, 'grammar.case.accusative.grammar.example.2', 'example'),
    ('case.accusative', 2, 'grammar.case.accusative.gap.1', 'exercise'),
    ('case.accusative', 3, 'grammar.case.accusative.gap.2', 'exercise'),
    ('case.accusative', 4, 'grammar.case.accusative.gap.3', 'exercise'),
    ('case.accusative', 5, 'grammar.case.accusative.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.dative_preposition' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.dative_preposition', 0, 'grammar.case.dative_preposition.grammar.example.1', 'example'),
    ('case.dative_preposition', 1, 'grammar.case.dative_preposition.grammar.example.2', 'example'),
    ('case.dative_preposition', 2, 'grammar.case.dative_preposition.gap.1', 'exercise'),
    ('case.dative_preposition', 3, 'grammar.case.dative_preposition.gap.2', 'exercise'),
    ('case.dative_preposition', 4, 'grammar.case.dative_preposition.gap.3', 'exercise'),
    ('case.dative_preposition', 5, 'grammar.case.dative_preposition.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'plural.noun' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('plural.noun', 0, 'grammar.plural.noun.grammar.example.1', 'example'),
    ('plural.noun', 1, 'grammar.plural.noun.grammar.example.2', 'example'),
    ('plural.noun', 2, 'grammar.plural.noun.gap.1', 'exercise'),
    ('plural.noun', 3, 'grammar.plural.noun.gap.2', 'exercise'),
    ('plural.noun', 4, 'grammar.plural.noun.gap.3', 'exercise'),
    ('plural.noun', 5, 'grammar.plural.noun.choice.1', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'preposition.choice' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('preposition.choice', 0, 'grammar.preposition.choice.grammar.example.1', 'example'),
    ('preposition.choice', 1, 'grammar.preposition.choice.grammar.example.2', 'example'),
    ('preposition.choice', 2, 'grammar.preposition.choice.gap.1', 'exercise'),
    ('preposition.choice', 3, 'grammar.preposition.choice.gap.2', 'exercise'),
    ('preposition.choice', 4, 'grammar.preposition.choice.gap.3', 'exercise'),
    ('preposition.choice', 5, 'grammar.preposition.choice.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'negation.nicht_kein' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('negation.nicht_kein', 0, 'grammar.negation.nicht_kein.grammar.example.1', 'example'),
    ('negation.nicht_kein', 1, 'grammar.negation.nicht_kein.grammar.example.2', 'example'),
    ('negation.nicht_kein', 2, 'grammar.negation.nicht_kein.gap.1', 'exercise'),
    ('negation.nicht_kein', 3, 'grammar.negation.nicht_kein.gap.2', 'exercise'),
    ('negation.nicht_kein', 4, 'grammar.negation.nicht_kein.gap.3', 'exercise'),
    ('negation.nicht_kein', 5, 'grammar.negation.nicht_kein.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_choice.false_friend' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_choice.false_friend', 0, 'grammar.word_choice.false_friend.grammar.example.1', 'example'),
    ('word_choice.false_friend', 1, 'grammar.word_choice.false_friend.grammar.example.2', 'example'),
    ('word_choice.false_friend', 2, 'grammar.word_choice.false_friend.choice.1', 'exercise'),
    ('word_choice.false_friend', 3, 'grammar.word_choice.false_friend.choice.2', 'exercise'),
    ('word_choice.false_friend', 4, 'grammar.word_choice.false_friend.gap.1', 'exercise'),
    ('word_choice.false_friend', 5, 'grammar.word_choice.false_friend.choice.3', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_choice.other' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_choice.other', 0, 'grammar.word_choice.other.grammar.example.1', 'example'),
    ('word_choice.other', 1, 'grammar.word_choice.other.grammar.example.2', 'example'),
    ('word_choice.other', 2, 'grammar.word_choice.other.gap.1', 'exercise'),
    ('word_choice.other', 3, 'grammar.word_choice.other.gap.2', 'exercise'),
    ('word_choice.other', 4, 'grammar.word_choice.other.gap.3', 'exercise'),
    ('word_choice.other', 5, 'grammar.word_choice.other.choice.1', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'word_order.verb_final' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('word_order.verb_final', 0, 'grammar.word_order.verb_final.grammar.example.1', 'example'),
    ('word_order.verb_final', 1, 'grammar.word_order.verb_final.grammar.example.2', 'example'),
    ('word_order.verb_final', 2, 'grammar.word_order.verb_final.build.1', 'exercise'),
    ('word_order.verb_final', 3, 'grammar.word_order.verb_final.choice.1', 'exercise'),
    ('word_order.verb_final', 4, 'grammar.word_order.verb_final.choice.2', 'exercise'),
    ('word_order.verb_final', 5, 'grammar.word_order.verb_final.build.2', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'tense.choice' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('tense.choice', 0, 'grammar.tense.choice.grammar.example.1', 'example'),
    ('tense.choice', 1, 'grammar.tense.choice.grammar.example.2', 'example'),
    ('tense.choice', 2, 'grammar.tense.choice.choice.1', 'exercise'),
    ('tense.choice', 3, 'grammar.tense.choice.gap.1', 'exercise'),
    ('tense.choice', 4, 'grammar.tense.choice.gap.2', 'exercise'),
    ('tense.choice', 5, 'grammar.tense.choice.gap.3', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.accusative_preposition' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.accusative_preposition', 0, 'grammar.case.accusative_preposition.grammar.example.1', 'example'),
    ('case.accusative_preposition', 1, 'grammar.case.accusative_preposition.grammar.example.2', 'example'),
    ('case.accusative_preposition', 2, 'grammar.case.accusative_preposition.gap.1', 'exercise'),
    ('case.accusative_preposition', 3, 'grammar.case.accusative_preposition.gap.2', 'exercise'),
    ('case.accusative_preposition', 4, 'grammar.case.accusative_preposition.gap.3', 'exercise'),
    ('case.accusative_preposition', 5, 'grammar.case.accusative_preposition.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.two_way_preposition' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.two_way_preposition', 0, 'grammar.case.two_way_preposition.grammar.example.1', 'example'),
    ('case.two_way_preposition', 1, 'grammar.case.two_way_preposition.grammar.example.2', 'example'),
    ('case.two_way_preposition', 2, 'grammar.case.two_way_preposition.gap.1', 'exercise'),
    ('case.two_way_preposition', 3, 'grammar.case.two_way_preposition.gap.2', 'exercise'),
    ('case.two_way_preposition', 4, 'grammar.case.two_way_preposition.gap.3', 'exercise'),
    ('case.two_way_preposition', 5, 'grammar.case.two_way_preposition.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.dative_verb' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.dative_verb', 0, 'grammar.case.dative_verb.grammar.example.1', 'example'),
    ('case.dative_verb', 1, 'grammar.case.dative_verb.grammar.example.2', 'example'),
    ('case.dative_verb', 2, 'grammar.case.dative_verb.gap.1', 'exercise'),
    ('case.dative_verb', 3, 'grammar.case.dative_verb.gap.2', 'exercise'),
    ('case.dative_verb', 4, 'grammar.case.dative_verb.gap.3', 'exercise'),
    ('case.dative_verb', 5, 'grammar.case.dative_verb.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'case.pronoun' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('case.pronoun', 0, 'grammar.case.pronoun.grammar.example.1', 'example'),
    ('case.pronoun', 1, 'grammar.case.pronoun.grammar.example.2', 'example'),
    ('case.pronoun', 2, 'grammar.case.pronoun.gap.1', 'exercise'),
    ('case.pronoun', 3, 'grammar.case.pronoun.gap.2', 'exercise'),
    ('case.pronoun', 4, 'grammar.case.pronoun.gap.3', 'exercise'),
    ('case.pronoun', 5, 'grammar.case.pronoun.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'adjective.ending' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('adjective.ending', 0, 'grammar.adjective.ending.grammar.example.1', 'example'),
    ('adjective.ending', 1, 'grammar.adjective.ending.grammar.example.2', 'example'),
    ('adjective.ending', 2, 'grammar.adjective.ending.gap.1', 'exercise'),
    ('adjective.ending', 3, 'grammar.adjective.ending.gap.2', 'exercise'),
    ('adjective.ending', 4, 'grammar.adjective.ending.gap.3', 'exercise'),
    ('adjective.ending', 5, 'grammar.adjective.ending.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

delete from public.grammar_card_pieces g using public.grammar_cards c
where g.pattern_key = c.pattern_key and c.pattern_key = 'reflexive.pronoun' and c.owner = 'repo' and not c.hand_edited;
insert into public.grammar_card_pieces (pattern_key, position, piece_id, role)
select v.pattern_key, v.position::smallint, v.piece_id, v.role
from (values
    ('reflexive.pronoun', 0, 'grammar.reflexive.pronoun.grammar.example.1', 'example'),
    ('reflexive.pronoun', 1, 'grammar.reflexive.pronoun.grammar.example.2', 'example'),
    ('reflexive.pronoun', 2, 'grammar.reflexive.pronoun.gap.1', 'exercise'),
    ('reflexive.pronoun', 3, 'grammar.reflexive.pronoun.gap.2', 'exercise'),
    ('reflexive.pronoun', 4, 'grammar.reflexive.pronoun.gap.3', 'exercise'),
    ('reflexive.pronoun', 5, 'grammar.reflexive.pronoun.gap.4', 'exercise')
  ) as v (pattern_key, position, piece_id, role)
  join public.grammar_cards c on c.pattern_key = v.pattern_key and c.owner = 'repo' and not c.hand_edited;

-- Rows edited by hand are left as they are, and said here.
do $$
declare
  r record;
begin
  for r in select id from public.pieces where id = any(array['grammar.word_order.verb_second.grammar.example.1', 'grammar.word_order.verb_second.grammar.example.2', 'grammar.word_order.verb_second.choice.1', 'grammar.word_order.verb_second.build.1', 'grammar.word_order.verb_second.build.2', 'grammar.word_order.verb_second.choice.2', 'grammar.word_order.second_verb_end.grammar.example.1', 'grammar.word_order.second_verb_end.grammar.example.2', 'grammar.word_order.second_verb_end.build.1', 'grammar.word_order.second_verb_end.choice.1', 'grammar.word_order.second_verb_end.gap.1', 'grammar.word_order.second_verb_end.build.2', 'grammar.word_order.question.grammar.example.1', 'grammar.word_order.question.grammar.example.2', 'grammar.word_order.question.choice.1', 'grammar.word_order.question.build.1', 'grammar.word_order.question.build.2', 'grammar.word_order.question.choice.2', 'grammar.separable.prefix.grammar.example.1', 'grammar.separable.prefix.grammar.example.2', 'grammar.separable.prefix.build.1', 'grammar.separable.prefix.choice.1', 'grammar.separable.prefix.choice.2', 'grammar.separable.prefix.build.2', 'grammar.tense.perfekt_auxiliary.grammar.example.1', 'grammar.tense.perfekt_auxiliary.grammar.example.2', 'grammar.tense.perfekt_auxiliary.gap.1', 'grammar.tense.perfekt_auxiliary.gap.2', 'grammar.tense.perfekt_auxiliary.gap.3', 'grammar.tense.perfekt_auxiliary.choice.1', 'grammar.tense.participle.grammar.example.1', 'grammar.tense.participle.grammar.example.2', 'grammar.tense.participle.gap.1', 'grammar.tense.participle.gap.2', 'grammar.tense.participle.gap.3', 'grammar.tense.participle.choice.1', 'grammar.conjugation.ending.grammar.example.1', 'grammar.conjugation.ending.grammar.example.2', 'grammar.conjugation.ending.gap.1', 'grammar.conjugation.ending.gap.2', 'grammar.conjugation.ending.gap.3', 'grammar.conjugation.ending.gap.4', 'grammar.conjugation.stem_change.grammar.example.1', 'grammar.conjugation.stem_change.grammar.example.2', 'grammar.conjugation.stem_change.gap.1', 'grammar.conjugation.stem_change.gap.2', 'grammar.conjugation.stem_change.gap.3', 'grammar.conjugation.stem_change.gap.4', 'grammar.conjugation.modal.grammar.example.1', 'grammar.conjugation.modal.grammar.example.2', 'grammar.conjugation.modal.gap.1', 'grammar.conjugation.modal.gap.2', 'grammar.conjugation.modal.gap.3', 'grammar.conjugation.modal.build.1', 'grammar.gender.noun.grammar.example.1', 'grammar.gender.noun.grammar.example.2', 'grammar.gender.noun.gap.1', 'grammar.gender.noun.gap.2', 'grammar.gender.noun.gap.3', 'grammar.gender.noun.gap.4', 'grammar.article.missing_or_extra.grammar.example.1', 'grammar.article.missing_or_extra.grammar.example.2', 'grammar.article.missing_or_extra.choice.1', 'grammar.article.missing_or_extra.choice.2', 'grammar.article.missing_or_extra.choice.3', 'grammar.article.missing_or_extra.choice.4', 'grammar.case.accusative.grammar.example.1', 'grammar.case.accusative.grammar.example.2', 'grammar.case.accusative.gap.1', 'grammar.case.accusative.gap.2', 'grammar.case.accusative.gap.3', 'grammar.case.accusative.gap.4', 'grammar.case.dative_preposition.grammar.example.1', 'grammar.case.dative_preposition.grammar.example.2', 'grammar.case.dative_preposition.gap.1', 'grammar.case.dative_preposition.gap.2', 'grammar.case.dative_preposition.gap.3', 'grammar.case.dative_preposition.gap.4', 'grammar.plural.noun.grammar.example.1', 'grammar.plural.noun.grammar.example.2', 'grammar.plural.noun.gap.1', 'grammar.plural.noun.gap.2', 'grammar.plural.noun.gap.3', 'grammar.plural.noun.choice.1', 'grammar.preposition.choice.grammar.example.1', 'grammar.preposition.choice.grammar.example.2', 'grammar.preposition.choice.gap.1', 'grammar.preposition.choice.gap.2', 'grammar.preposition.choice.gap.3', 'grammar.preposition.choice.gap.4', 'grammar.negation.nicht_kein.grammar.example.1', 'grammar.negation.nicht_kein.grammar.example.2', 'grammar.negation.nicht_kein.gap.1', 'grammar.negation.nicht_kein.gap.2', 'grammar.negation.nicht_kein.gap.3', 'grammar.negation.nicht_kein.gap.4', 'grammar.word_choice.false_friend.grammar.example.1', 'grammar.word_choice.false_friend.grammar.example.2', 'grammar.word_choice.false_friend.choice.1', 'grammar.word_choice.false_friend.choice.2', 'grammar.word_choice.false_friend.gap.1', 'grammar.word_choice.false_friend.choice.3', 'grammar.word_choice.other.grammar.example.1', 'grammar.word_choice.other.grammar.example.2', 'grammar.word_choice.other.gap.1', 'grammar.word_choice.other.gap.2', 'grammar.word_choice.other.gap.3', 'grammar.word_choice.other.choice.1', 'grammar.word_order.verb_final.grammar.example.1', 'grammar.word_order.verb_final.grammar.example.2', 'grammar.word_order.verb_final.build.1', 'grammar.word_order.verb_final.choice.1', 'grammar.word_order.verb_final.choice.2', 'grammar.word_order.verb_final.build.2', 'grammar.tense.choice.grammar.example.1', 'grammar.tense.choice.grammar.example.2', 'grammar.tense.choice.choice.1', 'grammar.tense.choice.gap.1', 'grammar.tense.choice.gap.2', 'grammar.tense.choice.gap.3', 'grammar.case.accusative_preposition.grammar.example.1', 'grammar.case.accusative_preposition.grammar.example.2', 'grammar.case.accusative_preposition.gap.1', 'grammar.case.accusative_preposition.gap.2', 'grammar.case.accusative_preposition.gap.3', 'grammar.case.accusative_preposition.gap.4', 'grammar.case.two_way_preposition.grammar.example.1', 'grammar.case.two_way_preposition.grammar.example.2', 'grammar.case.two_way_preposition.gap.1', 'grammar.case.two_way_preposition.gap.2', 'grammar.case.two_way_preposition.gap.3', 'grammar.case.two_way_preposition.gap.4', 'grammar.case.dative_verb.grammar.example.1', 'grammar.case.dative_verb.grammar.example.2', 'grammar.case.dative_verb.gap.1', 'grammar.case.dative_verb.gap.2', 'grammar.case.dative_verb.gap.3', 'grammar.case.dative_verb.gap.4', 'grammar.case.pronoun.grammar.example.1', 'grammar.case.pronoun.grammar.example.2', 'grammar.case.pronoun.gap.1', 'grammar.case.pronoun.gap.2', 'grammar.case.pronoun.gap.3', 'grammar.case.pronoun.gap.4', 'grammar.adjective.ending.grammar.example.1', 'grammar.adjective.ending.grammar.example.2', 'grammar.adjective.ending.gap.1', 'grammar.adjective.ending.gap.2', 'grammar.adjective.ending.gap.3', 'grammar.adjective.ending.gap.4', 'grammar.reflexive.pronoun.grammar.example.1', 'grammar.reflexive.pronoun.grammar.example.2', 'grammar.reflexive.pronoun.gap.1', 'grammar.reflexive.pronoun.gap.2', 'grammar.reflexive.pronoun.gap.3', 'grammar.reflexive.pronoun.gap.4']::text[])
      and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the piece % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.id;
  end loop;
  for r in select id from public.topics where id = any('{}'::text[])
      and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the topic % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.id;
  end loop;
  for r in select pattern_key from public.grammar_cards
      where pattern_key = any(array['adjective.ending', 'article.missing_or_extra', 'case.accusative', 'case.accusative_preposition', 'case.dative_preposition', 'case.dative_verb', 'case.pronoun', 'case.two_way_preposition', 'conjugation.ending', 'conjugation.modal', 'conjugation.stem_change', 'gender.noun', 'negation.nicht_kein', 'plural.noun', 'preposition.choice', 'reflexive.pronoun', 'separable.prefix', 'tense.choice', 'tense.participle', 'tense.perfekt_auxiliary', 'word_choice.false_friend', 'word_choice.other', 'word_order.question', 'word_order.second_verb_end', 'word_order.verb_final', 'word_order.verb_second']::text[]) and owner = 'repo' and hand_edited loop
    raise warning 'seed conflict: the grammar card % was edited by hand; the seed left it (scripts/pieces.py conflicts)', r.pattern_key;
  end loop;
end $$;

select set_config('app.pieces_seed', '', false);
select set_config('app.pieces_catalog', '', false);
-- end of seed
