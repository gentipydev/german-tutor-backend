"""Say it again: right after a conversation the learner says up to three of
their own sentences once more, corrected, after the tutor.

- pick.py: which sentences (the review names them).
- voice.py: one short GPT-Live session reads them in the tutor's voice, and
  each clip is checked by a speech recogniser.
- sound.py: how a clip is trimmed and packed.
- repository.py: the table `session_sentences`.
- service.py: starts the reading, once, when the app asks.

What the learner records never leaves their phone."""
