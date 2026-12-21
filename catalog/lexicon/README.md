# The catalog's lexicon

What the checks know about German words, beyond a piece's own data.

- `nouns.json`: about 16,000 nouns in use, each with the article(s) it takes.
  The rule `article_fits` refuses an article the noun doesn't take; a noun
  that isn't here only gets the warning `article_known`. Add a noun by hand
  when the check says it hasn't met it.
- `words_de.txt.gz`: about 180,000 German word forms in use (and first names),
  one per line. The rule `spelling` warns about a word of a German field that
  isn't among them. It never blocks: a rare or new word is simply named.
- `words_more.txt`: words that list lacks and our content uses (grammar's own
  words, above all), one per line. Add yours by hand.

Apps don't need these files: the catalog's hash (what an app compares) doesn't
cover them; `catalog.json` holds their own hash (`lexicon_hash`), and the
backend checks content again when it changes.

## Where they come from, and their licence

Both are built by the content pipeline's lexicon (the repo
`german-tutor-content`) from the German and the English Wiktionary
(https://de.wiktionary.org, https://en.wiktionary.org), as extracted by
wiktextract (https://kaikki.org): the words that occur in sentences native
speakers wrote, with every form the dictionaries give them. The course's own
nouns are added to `nouns.json`.

The two files are therefore **under CC BY-SA 4.0**
(https://creativecommons.org/licenses/by-sa/4.0/), by Wiktionary's
contributors. They are data beside the code, not part of it.

Rebuilt 2026-12-18 (Wiktionary DE of 2026-12-13, EN of 2026-10-30).
