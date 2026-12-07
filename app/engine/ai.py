"""Optional AI step: reword one finished sentence in a warmer or a shorter tone (local Ollama).

This is the only thing the AI does. The rules, the template, the facts, the German text and the
explanation all come from the deterministic engine. Every rewrite is checked in code; if a check
fails, the model gets one retry with the reasons, and after that the template wording is kept.
"""
from __future__ import annotations

import re
from collections import Counter

from ..config import PROMPTS_DIR
from ..library import norm, numbers_in, placeholders, strip_placeholders
from ..ollama_client import OllamaClient, OllamaError

SENTENCE_SCHEMA = {"type": "object", "properties": {"sentence": {"type": "string"}}, "required": ["sentence"]}

# Word stems that would add an environmental benefit if they appeared more often than in the original.
ENV_STEMS = {
    "en": ["sustainab", "green", "eco", "natural", "nature", "clean", "responsib", "conscious", "planet",
           "earth", "environmentally", "climate", "neutral", "positive", "better", "best", "pure", "safe", "healthy",
           "renewable", "recycl", "compost", "biodegrad", "organic", "low", "zero", "gentle", "ethical",
           "friendly to", "kinder", "protect"],
    "de": ["nachhaltig", "grün", "öko", "natürlich", "natur", "sauber", "verantwort", "bewusst", "planet",
           "erde", "umweltfreund", "klima", "neutral", "positiv", "besser", "beste!", "rein!", "sicher", "gesund",
           "erneuerbar", "recycel", "rezykl", "kompost", "abbaubar", "bio", "null!", "schonend", "sanft", "ethisch",
           "schütz"],
}
STANDARD_STEMS = ["iso", "din", "certif", "zertifi", "label", "seal", "siegel", "ecolabel", "emas", "pef", "licen", "lizenz",
                  "verified", "verifiziert", "validated", "validiert", "audited", "geprüft", "tested", "approved", "anerkannt"]
LEGAL_REF = re.compile(r"(Regulation|Directive|Verordnung|Richtlinie|Delegated Regulation|Delegierte Verordnung)\s*\((?:EU|EG|EC)\)\s*(?:No\.?\s*|Nr\.\s*)?\d+/\d+"
                       r"|(?:EN\s+)?ISO\s+\d+(?:-\d+)?(?::\d{4})?|§\s*\d+\w*\s+\w+", re.I)
QUALIFIERS = {
    "en": ["not included", "does not reduce", "do not reduce", "not counted", "not suitable for home composting",
           "excluding carbon credits", "separately", "where available", "where collection", "as required by law",
           "only", "by weight", "not deducted", "other life-cycle stages", "eligibility only means", "does not show",
           "use biocides safely", "use plant protection products safely", "always read the label", "do not leave",
           "applicable minimum", "range a to g", "interim target", "independent verification", "separate statement"],
    "de": ["nicht eingeschlossen", "davon getrennt", "sofern vorhanden", "wie gesetzlich", "nur", "gewicht",
           "nicht angerechnet", "nicht eingerechnet", "andere lebenszyklusphasen", "biozidprodukte vorsichtig verwenden",
           "pflanzenschutzmittel vorsichtig verwenden", "etikett", "mindestanteil", "spektrum a bis g", "zwischenziel",
           "unabhängige überprüfung", "gesonderte angabe", "nicht"],
}
TONES = ("warm", "short")
# Labels that rules require at the start of a sentence (e.g. TX02: information shown separately from the fibre
# composition). They are kept exactly and never sent to the model.
FIXED_LABEL = re.compile(r"^(Separate statement|Gesonderte Angabe|Composition|Zusammensetzung|Ingredients|Zutaten)\s*:\s*")


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8")


def _stem_counts(text: str, stems: list[str]) -> Counter:
    """Count word stems. A stem ending in "!" counts only as a whole word (with German endings), so that
    "beste!" matches "beste/besten" but not "besteht", and "rein!" not "Reinigung"."""
    t = norm(strip_placeholders(text))
    out = Counter()
    for s in stems:
        if s.endswith("!"):
            pat = rf"(?<![a-zäöüß]){re.escape(s[:-1])}(?:e|en|er|es|em|n|s)?(?![a-zäöüß])"
        else:
            pat = rf"(?<![a-zäöüß]){re.escape(s)}"
        out[s] = len(re.findall(pat, t))
    return out


def protected_phrases(text: str, lang: str, values: dict[str, str] | None = None) -> list[str]:
    """Phrases the rewrite must keep word for word: legal references, qualifiers and the filled-in facts."""
    n = norm(text)
    out = [m.group(0) for m in LEGAL_REF.finditer(text)]
    out += [q for q in QUALIFIERS[lang] if q in n and q not in ("nur", "only", "nicht", "gewicht")]
    out += [v for v in (values or {}).values() if v and norm(v) in n]
    return list(dict.fromkeys(out))


_WORDS = re.compile(r"[a-zäöüß]+")
# Words a rewrite may add without adding content.
STRUCTURE_WORDS = {
    "en": {"good", "know", "here", "what", "your", "yours", "with", "this", "that", "these", "which", "from", "have",
           "each", "were", "will", "there", "they", "them", "just", "also", "inside", "about"},
    "de": {"gut", "wissen", "hier", "ihr", "ihre", "ihres", "ihrem", "ihren", "ihrer", "unser", "unsere", "unseres",
           "unserem", "unseren", "unserer", "dass", "diese", "dieser", "dieses", "diesem", "wird", "sind", "haben",
           "auch", "nach", "eine", "einen", "einem", "einer", "eines", "steckt", "darin", "davon", "dabei"},
}


# Framing words of the worked examples that are harmless if a model reuses them.
EXAMPLE_FRAMING = {"holding", "show", "contains", "product", "products", "produkt", "produkts", "produktes", "ihres", "enthält", "besteht"}
# Words a rewrite may drop without losing content (verbs of the template frame, fillers).
DROPPABLE = {
    "en": {"contains", "contain", "shown", "based", "assessed", "certified", "calculated", "measured", "stated",
           "which", "there", "their", "these", "those", "about", "levels", "level", "under", "where", "including",
           "implementation", "following", "statement", "certificate", "through", "within"},
    "de": {"bestandteil", "enthält", "belegt", "bewertet", "zertifiziert", "berechnet", "gemessen", "angegeben",
           "wollen", "umsetzungsplan", "folgende", "angabe", "einem", "einer", "eines", "einen", "diese", "dieser",
           "dieses", "diesem", "durch"},
}


def _content_words(text: str) -> set[str]:
    return {w for w in _WORDS.findall(norm(strip_placeholders(text))) if len(w) >= 4}


def _example_only_words(lang: str, tone: str, source: str) -> set[str]:
    """Words of the prompt's worked example that are not in the sentence being rewritten."""
    try:
        example = _prompt(f"tone_{tone}_{lang}").split("<data>")[0].split("Original:")[-1]
    except OSError:
        return set()
    return _content_words(example) - _content_words(source) - STRUCTURE_WORDS[lang] - EXAMPLE_FRAMING


def check_rewrite(source: str, output: str, lang: str, tone: str, values: dict[str, str] | None = None) -> list[str]:
    """Code checks for one tone rewrite. Returns the reasons it fails (empty = accepted)."""
    p: list[str] = []
    out = (output or "").strip()
    if not out:
        return ["empty answer"]
    if re.search(r"[^\u0000-\u024F\u2000-\u206F\u20AC\u00B0-\u00BF]", out):
        return ["unexpected characters (not Latin script)"]
    if sorted(placeholders(source)) != sorted(placeholders(out)):
        p.append("placeholders changed")
    if numbers_in(source) != numbers_in(out):
        p.append(f"numbers changed ({' '.join(numbers_in(source))} -> {' '.join(numbers_in(out))})")
    on = norm(out)
    for ph in protected_phrases(source, lang, values):
        if norm(ph) not in on:
            p.append(f"dropped '{ph}'")
    before, after = _stem_counts(source, ENV_STEMS[lang]), _stem_counts(out, ENV_STEMS[lang])
    added = [s for s in after if after[s] > before[s]]
    if added:
        p.append(f"added environmental wording ({', '.join(added)})")
    b, a = _stem_counts(source, STANDARD_STEMS), _stem_counts(out, STANDARD_STEMS)
    if any(a[s] > b[s] for s in a):
        p.append("added a standard, label or certificate")
    # Every content word of the original must still be there (inflections allowed): a rewrite may not
    # silently drop a clause such as "through permanent carbon removals" or "depend on local facilities".
    out_words = _content_words(out)
    def kept(w: str) -> bool:
        stem = w[:max(5, len(w) - 3)]
        return any(o.startswith(stem) or w.startswith(o[:max(5, len(o) - 3)]) for o in out_words)
    lost = sorted(w for w in _content_words(source) - DROPPABLE[lang] if len(w) >= 5 and not kept(w))
    if lost:
        p.append(f"dropped content ({', '.join(lost)})")
    new_words = out_words - _content_words(source) - STRUCTURE_WORDS[lang] - EXAMPLE_FRAMING
    copied = new_words & _example_only_words(lang, tone, source)
    if copied:
        p.append(f"copied words from the example ({', '.join(sorted(copied))})")
    if tone == "short" and len(out) >= len(source):
        p.append("not shorter than the original")
    if tone == "short" and len(new_words - copied) > 1:
        p.append(f"added new words ({', '.join(sorted(new_words - copied))}); a short version only removes words")
    if tone == "warm":
        if norm(out) == norm(source):
            p.append("unchanged (not warmer)")
        if len(out) > 1.6 * len(source) + 40:
            p.append("far too long")
    return p


def rewrite_tone(client: OllamaClient, model: str, sentence: str, lang: str, tone: str, values: dict[str, str],
                 extra_check=None) -> tuple[str | None, list[str]]:
    """Return (rewritten sentence or None, log). One retry with the reasons for rejection, then give up."""
    if tone not in TONES:
        return None, []
    log: list[str] = []
    m = FIXED_LABEL.match(sentence)
    if m:
        label, body = m.group(0).strip(), sentence[m.end():]
        out, log = rewrite_tone(client, model, body, lang, tone, values,
                                (lambda o: extra_check(f"{label} {o}")) if extra_check else None)
        return (f"{label} {out}" if out else None), log
    protected = protected_phrases(sentence, lang, values)
    feedback = ""
    for attempt in (1, 2):
        user = _prompt(f"tone_{tone}_{lang}").format(
            protected="\n".join(f"- {p}" for p in protected) or "- (none)", feedback=feedback, sentence=sentence)
        try:
            out = str(client.chat_json(model, _prompt("system"), user, SENTENCE_SCHEMA).get("sentence", "")).strip()
            if out[:1].islower():
                out = out[0].upper() + out[1:]
        except OllamaError as e:
            log.append(f"tone: model error: {e}")
            return None, log
        problems = check_rewrite(sentence, out, lang, tone, values)
        if extra_check and not problems:
            problems += extra_check(out)
        if not problems:
            log.append(f"tone: accepted on attempt {attempt}")
            return out, log
        log.append(f"tone: rejected attempt {attempt}: {'; '.join(problems)} | {out[:160]}")
        feedback = ("Your previous answer was rejected because: " + "; ".join(problems) +
                    ". Write it again and fix exactly these points.")
    return None, log
