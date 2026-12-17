"""When each spoken word of a take is heard: wav2vec2 MMS forced alignment
(torchaudio's MMS_FA), as the app's other word times were made
(tools/voice_timing/align.py, 2026-12-10).

It needs torch and torchaudio, which the backend's own environment doesn't
have: scripts/record_units.py runs it with the Python named by
ALIGN_PYTHON (e.g. a venv with torch 2.8 and torchaudio 2.8). The model is
loaded once for every take given.

Reads JSON lines on stdin, {"wav": PATH, "say": TEXT}, and writes one JSON
line per input on stdout: {"wav": PATH, "words": [{"word", "start", "end",
"score"}]}, times in ms into the WAV, `word` the spoken word as it was
aligned (lower case, letters only), `score` the least sure letter of it
(0 to 1: low means the word wasn't clearly there).

    ALIGN_PYTHON scripts/align_words.py < takes.jsonl > aligned.jsonl
"""

import json
import sys
import wave

ROMAN = {"ä": "a", "ö": "o", "ü": "u", "ß": "ss"}


def spoken_words(text: str) -> list[str]:
    """The words of [text] the aligner looks for: lower case, letters only
    (digits are spelled out in the text that is said; see record_units.SAY)."""
    words = ["".join(c for c in w if c.isalpha()) for w in text.lower().split()]
    return [w for w in words if w]


def main() -> None:
    import torch
    import torchaudio
    from torchaudio.pipelines import MMS_FA as bundle

    model = bundle.get_model(with_star=False)
    tokens, aligner = bundle.get_tokenizer(), bundle.get_aligner()
    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        with wave.open(job["wav"]) as w:
            rate = w.getframerate()
            pcm = torch.frombuffer(
                bytearray(w.readframes(w.getnframes())), dtype=torch.int16)
        wav = torchaudio.functional.resample(
            (pcm.float() / 32768).unsqueeze(0), rate, bundle.sample_rate)
        spelt = spoken_words(job["say"])
        roman = ["".join(ROMAN.get(c, c) for c in w) for w in spelt]
        with torch.inference_mode():
            emission, _ = model(wav)
            spans = aligner(emission[0], tokens(roman))
        ms = wav.size(1) / emission.size(1) / bundle.sample_rate * 1000
        words = [
            {
                "word": word,
                "start": round(span[0].start * ms),
                "end": round(span[-1].end * ms),
                "score": round(min(float(s.score) for s in span), 2),
            }
            for word, span in zip(spelt, spans)
        ]
        print(json.dumps({"wav": job["wav"], "words": words}, ensure_ascii=False),
              flush=True)


if __name__ == "__main__":
    main()
