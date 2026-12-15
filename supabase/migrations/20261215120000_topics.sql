-- Topic trainings (Beim Bäcker, Beim Arzt, Dein Wochenende, Am Bahnhof):
-- short, text-only practice the app shows on its Themen page. No tutor, no
-- voice: words, a dialogue, exercises, a score.
--
-- Additive only: three new tables. Like the others, only the FastAPI backend
-- reads and writes them (app/topics/): RLS is on with no policies and the
-- Data API roles have no grants.
--
-- `topics` and `topic_steps` are content, the same for everyone, seeded at
-- the end of this file from app/topics/content.json (scripts/topics_seed.py;
-- tests/test_topics_content.py checks they match). A step's `content` is the
-- step without its kind, validated by app/topics/schemas.py as it's read.
-- `learner_topic_progress` is one row per learner and topic: their best
-- result (the larger share right), their last, and how often they finished.
--
-- Way back (ask first):
--   drop table if exists public.learner_topic_progress, public.topic_steps,
--     public.topics;
--   delete from supabase_migrations.schema_migrations where version = '20261215120000';

create table public.topics (
  id text primary key check (id ~ '^[a-z][a-z0-9_]{1,40}$'),
  position smallint not null unique check (position >= 0),
  level public.cefr_level not null,
  title_de text not null check (char_length(title_de) between 1 and 80),
  title_en text not null check (char_length(title_en) between 1 and 80),
  blurb_de text not null check (char_length(blurb_de) between 1 and 120),
  blurb_en text not null check (char_length(blurb_en) between 1 and 120),
  drawing text not null check (drawing in ('bakery', 'doctor', 'weekend', 'station')),
  minutes smallint not null check (minutes between 1 and 30),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger topics_updated_at
  before update on public.topics
  for each row execute procedure extensions.moddatetime (updated_at);

-- A topic's steps in order, from 0: its words, a dialogue, then exercises.
create table public.topic_steps (
  topic_id text not null references public.topics (id) on delete cascade,
  position smallint not null check (position >= 0),
  kind text not null
    check (kind in ('words', 'dialogue', 'gap', 'build', 'article', 'match')),
  content jsonb not null check (jsonb_typeof(content) = 'object'),
  primary key (topic_id, position)
);

create table public.learner_topic_progress (
  learner_id uuid not null references public.learners (id) on delete cascade,
  topic_id text not null references public.topics (id) on delete cascade,
  best_correct smallint not null check (best_correct >= 0),
  best_total smallint not null check (best_total > 0),
  last_correct smallint not null check (last_correct >= 0),
  last_total smallint not null check (last_total > 0),
  times_done int not null default 1 check (times_done >= 1),
  first_done_at timestamptz not null default now(),
  last_done_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (learner_id, topic_id),
  check (best_correct <= best_total),
  check (last_correct <= last_total)
);

create trigger learner_topic_progress_updated_at
  before update on public.learner_topic_progress
  for each row execute procedure extensions.moddatetime (updated_at);

-- For the backend only, like the other tables.
alter table public.topics enable row level security;
alter table public.topic_steps enable row level security;
alter table public.learner_topic_progress enable row level security;

revoke all on table public.topics, public.topic_steps, public.learner_topic_progress
  from anon, authenticated;

-- seed: written by scripts/topics_seed.py from app/topics/content.json; edit those, not this
insert into public.topics
  (id, position, level, title_de, title_en, blurb_de, blurb_en, drawing, minutes)
values
  ('baecker', 0, 'A1', 'Beim Bäcker', 'At the bakery', 'Brot und Brötchen kaufen', 'Buying bread and rolls', 'bakery', 4),
  ('arzt', 1, 'A2', 'Beim Arzt', 'At the doctor''s', 'Sagen, was wehtut', 'Saying what hurts', 'doctor', 5),
  ('wochenende', 2, 'A1', 'Dein Wochenende', 'Your weekend', 'Pläne mit Freunden machen', 'Making plans with friends', 'weekend', 4),
  ('bahnhof', 3, 'A2', 'Am Bahnhof', 'At the station', 'Eine Fahrkarte kaufen', 'Buying a ticket', 'station', 5);

insert into public.topic_steps (topic_id, position, kind, content)
values
  ('baecker', 0, 'words', '{"words": [{"de": "Brot", "article": "das", "pos": "noun", "plural": "Brote", "en": "bread"}, {"de": "Brötchen", "article": "das", "pos": "noun", "plural": "Brötchen", "en": "bread roll"}, {"de": "Brezel", "article": "die", "pos": "noun", "plural": "Brezeln", "en": "pretzel"}, {"de": "Kuchen", "article": "der", "pos": "noun", "plural": "Kuchen", "en": "cake"}, {"de": "Stück", "article": "das", "pos": "noun", "plural": "Stücke", "en": "piece"}, {"de": "Tüte", "article": "die", "pos": "noun", "plural": "Tüten", "en": "bag"}, {"de": "bezahlen", "pos": "verb", "en": "to pay"}, {"de": "Ich hätte gern", "pos": "phrase", "en": "I''d like"}]}'),
  ('baecker', 1, 'dialogue', '{"partner": {"de": "Verkäuferin", "en": "Shop assistant"}, "lines": [{"who": "partner", "de": "Guten Morgen! Was darf es sein?", "en": "Good morning! What can I get you?"}, {"who": "learner", "choices": [{"de": "Guten Morgen! Ich hätte gern vier Brötchen, bitte.", "en": "Good morning! I''d like four rolls, please."}, {"de": "Gute Nacht! Bis morgen.", "en": "Good night! See you tomorrow."}, {"de": "Ich komme aus Spanien.", "en": "I''m from Spain."}]}, {"who": "partner", "de": "Gern. Sonst noch etwas?", "en": "Sure. Anything else?"}, {"who": "learner", "choices": [{"de": "Ja, eine Brezel und ein Stück Kuchen, bitte.", "en": "Yes, a pretzel and a piece of cake, please."}, {"de": "Ja, ich wohne hier.", "en": "Yes, I live here."}, {"de": "Wie spät ist es?", "en": "What time is it?"}]}, {"who": "partner", "de": "Alles klar. Das macht dann 6,20 Euro.", "en": "All right. That comes to 6.20 euros."}, {"who": "learner", "choices": [{"de": "Kann ich mit Karte bezahlen?", "en": "Can I pay by card?"}, {"de": "Ich habe Hunger.", "en": "I''m hungry."}, {"de": "Wo ist der Bahnhof?", "en": "Where is the station?"}]}, {"who": "partner", "de": "Ja, natürlich. Brauchen Sie eine Tüte?", "en": "Yes, of course. Do you need a bag?"}, {"who": "learner", "choices": [{"de": "Nein, danke. Ich habe eine Tasche dabei.", "en": "No, thanks. I''ve got a bag with me."}, {"de": "Ja, ich brauche einen Arzt.", "en": "Yes, I need a doctor."}, {"de": "Nein, ich trinke keinen Kaffee.", "en": "No, I don''t drink coffee."}]}, {"who": "partner", "de": "Vielen Dank! Einen schönen Tag noch!", "en": "Thank you! Have a nice day!"}, {"who": "learner", "de": "Danke, Ihnen auch! Tschüss!", "en": "Thanks, you too! Bye!"}]}'),
  ('baecker', 2, 'gap', '{"sentence": "Ich ___ gern ein Brot.", "options": ["hätte", "hat", "hätten"], "en": "I''d like a loaf of bread."}'),
  ('baecker', 3, 'article', '{"noun": "Brezel", "article": "die", "en": "the pretzel"}'),
  ('baecker', 4, 'build', '{"sentence": "___ ___ ___ zwei Brötchen, bitte.", "tiles": ["Ich", "hätte", "gern"], "en": "I''d like two rolls, please."}'),
  ('baecker', 5, 'match', '{"pairs": [{"de": "das Brot", "en": "bread"}, {"de": "der Kuchen", "en": "cake"}, {"de": "die Tüte", "en": "bag"}, {"de": "bezahlen", "en": "to pay"}]}'),
  ('baecker', 6, 'gap', '{"sentence": "Das ___ 6,20 Euro.", "options": ["macht", "mache", "machst"], "en": "That comes to 6.20 euros."}'),
  ('baecker', 7, 'article', '{"noun": "Kuchen", "article": "der", "en": "the cake"}'),
  ('baecker', 8, 'build', '{"sentence": "___ ___ ___ mit Karte bezahlen?", "tiles": ["Kann", "ich", "hier"], "en": "Can I pay by card here?"}'),
  ('arzt', 0, 'words', '{"words": [{"de": "Termin", "article": "der", "pos": "noun", "plural": "Termine", "en": "appointment"}, {"de": "Fieber", "article": "das", "pos": "noun", "en": "fever"}, {"de": "Husten", "article": "der", "pos": "noun", "en": "cough"}, {"de": "Rezept", "article": "das", "pos": "noun", "plural": "Rezepte", "en": "prescription"}, {"de": "Tablette", "article": "die", "pos": "noun", "plural": "Tabletten", "en": "tablet"}, {"de": "Apotheke", "article": "die", "pos": "noun", "plural": "Apotheken", "en": "pharmacy"}, {"de": "krank", "pos": "adjective", "en": "ill, sick"}, {"de": "wehtun", "pos": "verb", "en": "to hurt"}]}'),
  ('arzt', 1, 'dialogue', '{"partner": {"de": "Ärztin", "en": "Doctor"}, "lines": [{"who": "partner", "de": "Guten Tag! Was fehlt Ihnen denn?", "en": "Hello! What seems to be the problem?"}, {"who": "learner", "choices": [{"de": "Ich habe seit gestern Fieber und Husten.", "en": "I''ve had a fever and a cough since yesterday."}, {"de": "Ich hätte gern zwei Brötchen.", "en": "I''d like two rolls."}, {"de": "Mir geht es sehr gut, danke.", "en": "I''m very well, thank you."}]}, {"who": "partner", "de": "Das tut mir leid. Haben Sie auch Schmerzen?", "en": "I''m sorry to hear that. Are you in pain too?"}, {"who": "learner", "choices": [{"de": "Ja, mir tut der Kopf weh.", "en": "Yes, my head hurts."}, {"de": "Ja, ich habe um drei einen Termin.", "en": "Yes, I have an appointment at three."}, {"de": "Nein, ich fahre lieber mit dem Zug.", "en": "No, I''d rather take the train."}]}, {"who": "partner", "de": "Ich schreibe Ihnen ein Rezept. Nehmen Sie die Tabletten dreimal am Tag.", "en": "I''ll write you a prescription. Take the tablets three times a day."}, {"who": "learner", "choices": [{"de": "Bekomme ich die Tabletten in der Apotheke?", "en": "Do I get the tablets at the pharmacy?"}, {"de": "Wie viel kostet ein Stück Kuchen?", "en": "How much is a piece of cake?"}, {"de": "Ich gehe am Samstag ins Kino.", "en": "I''m going to the cinema on Saturday."}]}, {"who": "partner", "de": "Ja, genau. Und bleiben Sie bis Freitag zu Hause.", "en": "Yes, exactly. And stay at home until Friday."}, {"who": "learner", "choices": [{"de": "Gut, das mache ich. Vielen Dank!", "en": "All right, I''ll do that. Thank you very much!"}, {"de": "Nein, ich habe keinen Hunger.", "en": "No, I''m not hungry."}, {"de": "Fährt der Zug von Gleis 7?", "en": "Does the train leave from platform 7?"}]}, {"who": "partner", "de": "Gute Besserung!", "en": "Get well soon!"}, {"who": "learner", "de": "Danke! Auf Wiedersehen!", "en": "Thank you! Goodbye!"}]}'),
  ('arzt', 2, 'gap', '{"sentence": "Mir ___ der Kopf weh.", "options": ["tut", "tue", "tun"], "en": "My head hurts."}'),
  ('arzt', 3, 'article', '{"noun": "Rezept", "article": "das", "en": "the prescription"}'),
  ('arzt', 4, 'build', '{"sentence": "Ich ___ ___ ___.", "tiles": ["brauche", "einen", "Termin"], "en": "I need an appointment."}'),
  ('arzt', 5, 'match', '{"pairs": [{"de": "das Fieber", "en": "fever"}, {"de": "der Husten", "en": "cough"}, {"de": "die Apotheke", "en": "pharmacy"}, {"de": "krank", "en": "ill, sick"}]}'),
  ('arzt', 6, 'gap', '{"sentence": "Ich habe ___ zwei Tagen Husten.", "options": ["seit", "für", "um"], "en": "I''ve had a cough for two days."}'),
  ('arzt', 7, 'article', '{"noun": "Apotheke", "article": "die", "en": "the pharmacy"}'),
  ('arzt', 8, 'build', '{"sentence": "Ich ___ ___ ___ krank.", "tiles": ["bin", "seit", "Montag"], "en": "I''ve been ill since Monday."}'),
  ('wochenende', 0, 'words', '{"words": [{"de": "Wochenende", "article": "das", "pos": "noun", "plural": "Wochenenden", "en": "weekend"}, {"de": "Samstag", "article": "der", "pos": "noun", "plural": "Samstage", "en": "Saturday"}, {"de": "Fahrrad", "article": "das", "pos": "noun", "plural": "Fahrräder", "en": "bicycle"}, {"de": "Kino", "article": "das", "pos": "noun", "plural": "Kinos", "en": "cinema"}, {"de": "Park", "article": "der", "pos": "noun", "plural": "Parks", "en": "park"}, {"de": "Wetter", "article": "das", "pos": "noun", "en": "weather"}, {"de": "Sonne", "article": "die", "pos": "noun", "en": "sun"}, {"de": "Zeit haben", "pos": "phrase", "en": "to have time"}]}'),
  ('wochenende', 1, 'dialogue', '{"partner": {"de": "Lea", "en": "Lea, a friend"}, "lines": [{"who": "partner", "de": "Hallo! Was machst du am Wochenende?", "en": "Hi! What are you doing at the weekend?"}, {"who": "learner", "choices": [{"de": "Am Samstag fahre ich Fahrrad. Und du?", "en": "On Saturday I''m going cycling. And you?"}, {"de": "Eine Fahrkarte nach Berlin, bitte.", "en": "A ticket to Berlin, please."}, {"de": "Ja, das macht 6,20 Euro.", "en": "Yes, that''s 6.20 euros."}]}, {"who": "partner", "de": "Ich gehe am Sonntag ins Kino. Kommst du mit?", "en": "I''m going to the cinema on Sunday. Do you want to come?"}, {"who": "learner", "choices": [{"de": "Ja, gern! Wann beginnt der Film?", "en": "Yes, I''d love to! When does the film start?"}, {"de": "Nein, ich bin Lehrerin.", "en": "No, I''m a teacher."}, {"de": "Ja, zwei Brötchen, bitte.", "en": "Yes, two rolls, please."}]}, {"who": "partner", "de": "Um acht. Hast du am Samstag auch Zeit? Wir können ein Picknick im Park machen.", "en": "At eight. Are you free on Saturday too? We can have a picnic in the park."}, {"who": "learner", "choices": [{"de": "Ja, am Nachmittag habe ich Zeit.", "en": "Yes, I''m free in the afternoon."}, {"de": "Nein, das Gleis ist hier.", "en": "No, the platform is here."}, {"de": "Ja, ich habe einen Hund.", "en": "Yes, I have a dog."}]}, {"who": "partner", "de": "Super! Hoffentlich ist das Wetter schön.", "en": "Great! Hopefully the weather will be nice."}, {"who": "learner", "choices": [{"de": "Ja, ich hoffe, die Sonne scheint!", "en": "Yes, I hope the sun is shining!"}, {"de": "Nein, ich brauche keine Tüte.", "en": "No, I don''t need a bag."}, {"de": "Ja, der Zug hat Verspätung.", "en": "Yes, the train is late."}]}, {"who": "partner", "de": "Dann bis Samstag! Tschüss!", "en": "See you on Saturday, then! Bye!"}, {"who": "learner", "de": "Bis Samstag! Tschüss!", "en": "See you on Saturday! Bye!"}]}'),
  ('wochenende', 2, 'article', '{"noun": "Wochenende", "article": "das", "en": "the weekend"}'),
  ('wochenende', 3, 'gap', '{"sentence": "Am Samstag ___ ich Fahrrad.", "options": ["fahre", "fährst", "fahren"], "en": "On Saturday I''m going cycling."}'),
  ('wochenende', 4, 'match', '{"pairs": [{"de": "das Fahrrad", "en": "bicycle"}, {"de": "das Kino", "en": "cinema"}, {"de": "das Wetter", "en": "weather"}, {"de": "die Sonne", "en": "sun"}]}'),
  ('wochenende', 5, 'build', '{"sentence": "___ ___ am Sonntag ___?", "tiles": ["Hast", "du", "Zeit"], "en": "Are you free on Sunday?"}'),
  ('wochenende', 6, 'gap', '{"sentence": "Ich gehe am Sonntag ___ Kino.", "options": ["ins", "im", "in"], "en": "I''m going to the cinema on Sunday."}'),
  ('wochenende', 7, 'article', '{"noun": "Park", "article": "der", "en": "the park"}'),
  ('wochenende', 8, 'build', '{"sentence": "Wir ___ ___ ___ im Park.", "tiles": ["machen", "ein", "Picknick"], "en": "We''re having a picnic in the park."}'),
  ('bahnhof', 0, 'words', '{"words": [{"de": "Zug", "article": "der", "pos": "noun", "plural": "Züge", "en": "train"}, {"de": "Fahrkarte", "article": "die", "pos": "noun", "plural": "Fahrkarten", "en": "ticket"}, {"de": "Gleis", "article": "das", "pos": "noun", "plural": "Gleise", "en": "platform"}, {"de": "Abfahrt", "article": "die", "pos": "noun", "plural": "Abfahrten", "en": "departure"}, {"de": "Verspätung", "article": "die", "pos": "noun", "plural": "Verspätungen", "en": "delay"}, {"de": "Schalter", "article": "der", "pos": "noun", "plural": "Schalter", "en": "ticket counter"}, {"de": "umsteigen", "pos": "verb", "en": "to change trains"}, {"de": "hin und zurück", "pos": "phrase", "en": "there and back, return"}]}'),
  ('bahnhof', 1, 'dialogue', '{"partner": {"de": "Bahnmitarbeiter", "en": "Ticket clerk"}, "lines": [{"who": "partner", "de": "Guten Tag! Wohin möchten Sie fahren?", "en": "Hello! Where would you like to go?"}, {"who": "learner", "choices": [{"de": "Einmal nach Hamburg, bitte. Hin und zurück.", "en": "One ticket to Hamburg, please. A return."}, {"de": "Ich habe seit gestern Fieber.", "en": "I''ve had a fever since yesterday."}, {"de": "Am Wochenende gehe ich ins Kino.", "en": "At the weekend I''m going to the cinema."}]}, {"who": "partner", "de": "Gern. Wann möchten Sie fahren?", "en": "Certainly. When would you like to travel?"}, {"who": "learner", "choices": [{"de": "Heute Nachmittag, so gegen drei.", "en": "This afternoon, around three."}, {"de": "Mit Karte, bitte.", "en": "By card, please."}, {"de": "Ich nehme ein Stück Kuchen.", "en": "I''ll have a piece of cake."}]}, {"who": "partner", "de": "Der Zug um 15:12 Uhr fährt direkt. Sie müssen nicht umsteigen.", "en": "The 3:12 pm train is direct. You don''t have to change."}, {"who": "learner", "choices": [{"de": "Super. Was kostet die Fahrkarte?", "en": "Great. How much is the ticket?"}, {"de": "Mir tut der Kopf weh.", "en": "My head hurts."}, {"de": "Ich hätte gern eine Brezel.", "en": "I''d like a pretzel."}]}, {"who": "partner", "de": "Das macht 79 Euro.", "en": "That comes to 79 euros."}, {"who": "learner", "choices": [{"de": "Hier, bitte. Von welchem Gleis fährt der Zug?", "en": "Here you are. Which platform does the train leave from?"}, {"de": "Ja, ich fahre gern Fahrrad.", "en": "Yes, I like cycling."}, {"de": "Nehmen Sie die Tabletten dreimal am Tag.", "en": "Take the tablets three times a day."}]}, {"who": "partner", "de": "Von Gleis 7. Heute hat er leider zehn Minuten Verspätung.", "en": "From platform 7. Unfortunately, it''s ten minutes late today."}, {"who": "learner", "de": "Kein Problem. Vielen Dank!", "en": "No problem. Thank you very much!"}]}'),
  ('bahnhof', 2, 'gap', '{"sentence": "Der Zug fährt ___ Gleis 7.", "options": ["von", "nach", "mit"], "en": "The train leaves from platform 7."}'),
  ('bahnhof', 3, 'article', '{"noun": "Fahrkarte", "article": "die", "en": "the ticket"}'),
  ('bahnhof', 4, 'build', '{"sentence": "___ ___ ___ nächste Zug nach Hamburg?", "tiles": ["Wann", "fährt", "der"], "en": "When does the next train to Hamburg leave?"}'),
  ('bahnhof', 5, 'match', '{"pairs": [{"de": "der Zug", "en": "train"}, {"de": "das Gleis", "en": "platform"}, {"de": "die Abfahrt", "en": "departure"}, {"de": "die Verspätung", "en": "delay"}]}'),
  ('bahnhof', 6, 'gap', '{"sentence": "In Köln müssen Sie ___.", "options": ["umsteigen", "umsteigt", "umsteige"], "en": "You have to change trains in Cologne."}'),
  ('bahnhof', 7, 'article', '{"noun": "Gleis", "article": "das", "en": "the platform"}'),
  ('bahnhof', 8, 'build', '{"sentence": "Der Zug hat ___ ___ ___.", "tiles": ["zehn", "Minuten", "Verspätung"], "en": "The train is ten minutes late."}');
-- end of seed
