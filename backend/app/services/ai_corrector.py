import json, os, re
import urllib.request
from typing import Dict, List, Optional, Tuple

try:
    from spellchecker import SpellChecker as _SpellChecker
    _SPELL_CHECKER_AVAILABLE = True
except ImportError:  # pragma: no cover
    _SpellChecker = None
    _SPELL_CHECKER_AVAILABLE = False

from ..schemas import CorrectionResponse

try:
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover
    AsyncOpenAI = None

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:latest")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "20"))
OLLAMA_ENABLED = os.getenv("OLLAMA_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}

# ---------------------------------------------------------------------------
# Word-level spelling fixes
# ---------------------------------------------------------------------------
COMMON_FIXES = {
    "recieved": "received", "assigment": "assignment", "tomorow": "tomorrow",
    "seperate": "separate", "occured": "occurred", "definately": "definitely",
    "teh": "the", "enviroment": "environment", "comming": "coming",
    "wierd": "weird", "intial": "initial", "finaly": "finally",
    "beleive": "believe", "acheive": "achieve", "beginingg": "beginning",
    "succes": "success", "succesful": "successful", "mispell": "misspell",
    "misspelle": "misspell", "langauge": "language", "goverment": "government",
    "adn": "and", "dosen": "doesn", "dont": "don't", "cant": "can't",
    "wont": "won't", "im": "I'm", "thier": "their", "wier": "wire",
    "practise": "practice", "accomodate": "accommodate", "aquire": "acquire",
    "arguement": "argument", "bussiness": "business", "catagory": "category",
    "cemetary": "cemetery", "concious": "conscious", "dissapear": "disappear",
    "existance": "existence", "firey": "fiery", "foriegn": "foreign",
    "goverment": "government", "grammer": "grammar", "harrass": "harass",
    "ignorance": "ignorance", "immitate": "imitate", "innoculate": "inoculate",
    "knowlege": "knowledge", "liason": "liaison", "milennium": "millennium",
    "miniscule": "minuscule", "neccessary": "necessary", "noticable": "noticeable",
    "occassion": "occasion", "perseverence": "perseverance", "priviledge": "privilege",
    "pronounciation": "pronunciation", "publically": "publicly", "recieve": "receive",
    "relevent": "relevant", "rythm": "rhythm", "seize": "seize",
    "supercede": "supersede", "temperament": "temperament", "untill": "until",
    "vaccum": "vacuum", "wehther": "whether", "writting": "writing",
    "absense": "absence", "acceptible": "acceptable", "accessable": "accessible",
    "accomodation": "accommodation", "wich": "which", "becuase": "because",
    "woud": "would", "coud": "could", "shoud": "should", "youre": "you're",
    "theyre": "they're", "were": "were", "yous": "you", "ain": "am not",
    "alot": "a lot", "alright": "all right", "eachother": "each other",
    "infact": "in fact", "inspite": "in spite", "aswell": "as well",
}

TANGLISH_FIXES = {
    "gud": "good", "badi": "very", "bahut": "very", "kya": "what",
    "hai": "is", "aur": "and", "kha": "eat", "sirf": "only",
    "mast": "great", "sahi": "correct", "masti": "fun", "padhai": "studies",
    "kam": "work", "nxt": "next", "vry": "very", "gr8": "great",
    "u": "you", "r": "are", "ur": "your", "plz": "please",
    "pls": "please", "thx": "thanks", "ty": "thank you", "btw": "by the way",
    "omg": "oh my god", "lol": "laughing out loud", "brb": "be right back",
}

# ---------------------------------------------------------------------------
# Spell checker singleton (pyspellchecker – lazy init)
# ---------------------------------------------------------------------------
_spell: "Optional[object]" = None

def _get_spell(mode: str = "english"):
    """Return a cached SpellChecker instance, loading it once per process."""
    global _spell
    if not _SPELL_CHECKER_AVAILABLE:
        return None
    if _spell is None:
        _spell = _SpellChecker(language="en", distance=2)
        # Teach the checker that our COMMON_FIXES corrections are valid words
        _spell.word_frequency.load_words(list(COMMON_FIXES.values()))
    return _spell


def _spell_check_word(word: str, mode: str) -> Optional[str]:
    """
    Return the best spelling suggestion for `word`, or None if it's correct.
    Skips very short words (≤2 chars), numbers, proper-noun-like tokens, etc.
    """
    # Skip non-alphabetic, very short, all-caps (acronyms), or already in dict
    clean = re.sub(r"[^a-zA-Z'-]", "", word)
    if len(clean) <= 2:
        return None
    if clean.upper() == clean:   # all caps = acronym
        return None
    if clean[0].isupper() and len(clean) > 1 and clean[1:].islower():
        # Looks like a proper noun — skip
        return None

    lower = clean.lower()

    # 1. Check our COMMON_FIXES dictionary first (highest priority)
    if lower in COMMON_FIXES:
        return COMMON_FIXES[lower]

    # 2. Use pyspellchecker
    checker = _get_spell(mode)
    if checker is None:
        return None

    # unknown() returns a set of words the checker doesn't recognise
    if lower not in checker:
        candidates = checker.candidates(lower)
        if candidates:
            # correction() returns the single most likely correction
            suggestion = checker.correction(lower)
            if suggestion and suggestion != lower:
                # Preserve original capitalisation
                if word[0].isupper():
                    return suggestion[0].upper() + suggestion[1:]
                return suggestion

    return None


def get_openai_client():
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or not api_key.startswith("sk"):
        raise RuntimeError("OPENAI_API_KEY is not configured or invalid.")
    if AsyncOpenAI is None:
        raise RuntimeError("OpenAI SDK is unavailable.")
    return AsyncOpenAI(api_key=api_key)


SYSTEM = """
You are SpellSense AI. Correct spelling and contextually justified grammar.
Preserve meaning and tone. Do not change valid words. Respect technical terms.
In Hinglish and Tanglish, preserve normal Hindi-English code switching.
Return only the requested structured data. Include start and end character offsets for each error.
"""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "corrected": {"type": "string"},
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "original": {"type": "string"},
                    "corrected": {"type": "string"},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                    "category": {"type": "string", "enum": ["spelling", "grammar", "punctuation", "word_choice"]},
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                },
                "required": ["original", "corrected", "confidence", "reason", "category"],
            },
        },
    },
    "required": ["corrected", "errors"],
}


def _apply_word_fix(word: str, mode: str):
    """
    Return (fixed_word, category) or (original_word, None) if no fix needed.
    Priority: Tanglish/Hinglish -> COMMON_FIXES dict -> pyspellchecker engine.
    """
    stripped = re.sub(r"^[^a-zA-Z']+|[^a-zA-Z']+$", "", word)
    normalized = stripped.lower()

    if not normalized:
        return word, None

    # 1. Tanglish / Hinglish mode transliterations
    if mode in {"hinglish", "tanglish"}:
        translated = TANGLISH_FIXES.get(normalized)
        if translated:
            return translated, "spelling"

    # 2. Hardcoded COMMON_FIXES dict (highest confidence)
    if normalized in COMMON_FIXES:
        fix = COMMON_FIXES[normalized]
        if word[0].isupper() and not fix[0].isupper():
            fix = fix[0].upper() + fix[1:]
        return fix, "spelling"

    # 3. pyspellchecker - catches arbitrary misspellings like "helo", "wrold", etc.
    suggestion = _spell_check_word(word, mode)
    if suggestion and suggestion.lower() != normalized:
        return suggestion, "spelling"

    return word, None


def _apply_code_syntax_fixups(text: str):
    corrected = text
    issues = []

    for line in corrected.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        if re.match(r"^(if|elif|while)\s+.+\s=\s.+:$", stripped, flags=re.IGNORECASE):
            fixed = re.sub(r"\s=\s(?![=])", " == ", stripped, count=1)
            if fixed != stripped:
                start = text.find(stripped)
                issues.append({
                    "original": stripped, "corrected": fixed, "confidence": 0.96,
                    "reason": "Comparison operator should use == in a conditional expression.",
                    "category": "grammar",
                    "start": start if start != -1 else None,
                    "end": (start + len(stripped)) if start != -1 else None,
                })
                corrected = corrected.replace(stripped, fixed, 1)

        if re.match(r"^\s*print\s*\(.+[^)]$", stripped, flags=re.IGNORECASE):
            fixed = stripped + ")"
            if fixed != stripped:
                start = text.find(stripped)
                issues.append({
                    "original": stripped, "corrected": fixed, "confidence": 0.94,
                    "reason": "Missing closing parenthesis in a print statement.",
                    "category": "punctuation",
                    "start": start if start != -1 else None,
                    "end": (start + len(stripped)) if start != -1 else None,
                })
                corrected = corrected.replace(stripped, fixed, 1)

    return corrected, issues


# ---------------------------------------------------------------------------
# Comprehensive rule-based grammar + spelling + word-choice rules
# Each tuple: (regex_pattern, replacement, category, reason)
# We compute positions after matching in the original text.
# ---------------------------------------------------------------------------
GRAMMAR_RULES: List[Tuple[str, str, str, str]] = [
    # ---- Subject-verb agreement ----
    (r"\bI are\b", "I am", "grammar", "Subject-verb agreement: use 'am' with 'I'."),
    (r"\bI is\b", "I am", "grammar", "Subject-verb agreement: use 'am' with 'I'."),
    (r"\bI has\b", "I have", "grammar", "Subject-verb agreement: use 'have' with 'I'."),
    (r"\bhe have\b", "he has", "grammar", "Subject-verb agreement: use 'has' with 'he'."),
    (r"\bshe have\b", "she has", "grammar", "Subject-verb agreement: use 'has' with 'she'."),
    (r"\bit have\b", "it has", "grammar", "Subject-verb agreement: use 'has' with 'it'."),
    (r"\bhe don't\b", "he doesn't", "grammar", "Subject-verb agreement: use 'doesn't' with 'he'."),
    (r"\bshe don't\b", "she doesn't", "grammar", "Subject-verb agreement: use 'doesn't' with 'she'."),
    (r"\bit don't\b", "it doesn't", "grammar", "Subject-verb agreement: use 'doesn't' with 'it'."),
    (r"\bthey is\b", "they are", "grammar", "Subject-verb agreement: use 'are' with 'they'."),
    (r"\bwe is\b", "we are", "grammar", "Subject-verb agreement: use 'are' with 'we'."),
    (r"\byou is\b", "you are", "grammar", "Subject-verb agreement: use 'are' with 'you'."),
    (r"\bthere is many\b", "there are many", "grammar", "Subject-verb agreement: use 'are' with plural."),
    (r"\bthere is a lot of people\b", "there are a lot of people", "grammar", "Subject-verb agreement."),
    (r"\bthis are\b", "these are", "grammar", "Determiner agreement: use 'these' with plural."),
    (r"\bthat are\b", "those are", "grammar", "Determiner agreement: use 'those' with plural."),
    (r"\bhe go\b", "he goes", "grammar", "Subject-verb agreement: use 'goes' with 'he'."),
    (r"\bshe go\b", "she goes", "grammar", "Subject-verb agreement: use 'goes' with 'she'."),
    (r"\bit go\b", "it goes", "grammar", "Subject-verb agreement: use 'goes' with 'it'."),
    (r"\bhe do\b", "he does", "grammar", "Subject-verb agreement: use 'does' with 'he'."),
    (r"\bshe do\b", "she does", "grammar", "Subject-verb agreement: use 'does' with 'she'."),
    (r"\bit do\b", "it does", "grammar", "Subject-verb agreement: use 'does' with 'it'."),

    # ---- Article errors ----
    (r"\ba apple\b", "an apple", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba egg\b", "an egg", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba hour\b", "an hour", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba honest\b", "an honest", "grammar", "Article: use 'an' before silent-h words."),
    (r"\ba umbrella\b", "an umbrella", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba orange\b", "an orange", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba ice\b", "an ice", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ba owl\b", "an owl", "grammar", "Article: use 'an' before vowel sounds."),
    (r"\ban university\b", "a university", "grammar", "Article: use 'a' before 'university' (starts with 'yu' sound)."),
    (r"\ban united\b", "a united", "grammar", "Article: use 'a' before 'united' (starts with 'yu' sound)."),
    (r"\ban user\b", "a user", "grammar", "Article: use 'a' before 'user' (starts with 'yu' sound)."),
    (r"\ban european\b", "a European", "grammar", "Article: use 'a' before 'European' (starts with 'yu' sound)."),

    # ---- Homophones / wrong word ----
    (r"\btheir going\b", "they're going", "word_choice", "'Their' shows possession; use 'they're' (they are) here."),
    (r"\btheir coming\b", "they're coming", "word_choice", "'Their' shows possession; use 'they're' here."),
    (r"\btheir doing\b", "they're doing", "word_choice", "Use 'they're' (they are) instead of 'their'."),
    (r"\btheir is\b", "there is", "word_choice", "Use 'there is' (location) instead of 'their is'."),
    (r"\btheir are\b", "there are", "word_choice", "Use 'there are' (location) instead of 'their are'."),
    (r"\byour welcome\b", "you're welcome", "word_choice", "'Your' is possessive; use 'you're' (you are) welcome."),
    (r"\byour going\b", "you're going", "word_choice", "'Your' is possessive; use 'you're' (you are) going."),
    (r"\byour right\b", "you're right", "word_choice", "'Your' is possessive; use 'you're' (you are) right."),
    (r"\bits a\b", "it's a", "word_choice", "'Its' is possessive; use 'it's' (it is) here."),
    (r"\bits the\b", "it's the", "word_choice", "'Its' is possessive; use 'it's' (it is) here."),
    (r"\bits going\b", "it's going", "word_choice", "Use 'it's' (it is) instead of 'its'."),
    (r"\beffect\b(?= (?:the|your|our|my|his|her|their|a|an) )", "affect", "word_choice", "'Affect' is the verb; 'effect' is the noun."),
    (r"\blose\b(?= (?:your|my|his|her|their|the|a|an) )", "lose", "word_choice", "Verify: 'lose' means to not win; 'loose' means not tight."),
    (r"\bthen\b(?= (?:better|worse|more|less|greater|fewer|older|younger|taller|shorter|faster|slower|bigger|smaller) )", "than", "word_choice", "Use 'than' for comparisons, not 'then'."),
    (r"\bpassed\b(?= (?:the|a|an|by|away|through|over) )", "past", "word_choice", "'Past' is the noun/preposition; 'passed' is the past tense of 'pass'."),
    (r"\bwho's\b(?= [a-z]+(?:s|'s)\b)", "whose", "word_choice", "'Whose' is possessive; 'who's' means 'who is'."),
    (r"\bwere\b(?= going| you| we| they| he| she)", "were", "word_choice", "Check: 'were' vs 'where' — 'were' is correct for past tense to be."),
    (r"\bto\b (?=much|many|often|late|early|soon|far|long|hard|fast|slow|loud|quiet)\b", "too", "word_choice", "Use 'too' (meaning 'also' or 'excessively'), not 'to'."),

    # ---- Verb tense / irregular verbs ----
    (r"\bI have went\b", "I have gone", "grammar", "Irregular verb: use 'gone' with 'have'."),
    (r"\bI have ate\b", "I have eaten", "grammar", "Irregular verb: use 'eaten' with 'have'."),
    (r"\bI have drank\b", "I have drunk", "grammar", "Irregular verb: use 'drunk' with 'have'."),
    (r"\bI have came\b", "I have come", "grammar", "Irregular verb: use 'come' with 'have'."),
    (r"\bI have ran\b", "I have run", "grammar", "Irregular verb: use 'run' with 'have'."),
    (r"\bI have saw\b", "I have seen", "grammar", "Irregular verb: use 'seen' with 'have'."),
    (r"\bI have did\b", "I have done", "grammar", "Irregular verb: use 'done' with 'have'."),
    (r"\bI have took\b", "I have taken", "grammar", "Irregular verb: use 'taken' with 'have'."),
    (r"\bI have wrote\b", "I have written", "grammar", "Irregular verb: use 'written' with 'have'."),
    (r"\bI goed\b", "I went", "grammar", "Irregular verb: past tense of 'go' is 'went'."),
    (r"\bI catched\b", "I caught", "grammar", "Irregular verb: past tense of 'catch' is 'caught'."),
    (r"\bI buyed\b", "I bought", "grammar", "Irregular verb: past tense of 'buy' is 'bought'."),
    (r"\bI thinked\b", "I thought", "grammar", "Irregular verb: past tense of 'think' is 'thought'."),
    (r"\bhe goed\b", "he went", "grammar", "Irregular verb: past tense of 'go' is 'went'."),
    (r"\bshe goed\b", "she went", "grammar", "Irregular verb: past tense of 'go' is 'went'."),
    (r"\bI am go to\b", "I am going to", "grammar", "Verb form: use gerund 'going' after 'am'."),
    (r"\bI am go\b", "I am going", "grammar", "Verb form: use gerund 'going' after 'am'."),

    # ---- Double negatives ----
    (r"\bdon't know nothing\b", "don't know anything", "grammar", "Double negative: use 'anything' instead of 'nothing'."),
    (r"\bcan't do nothing\b", "can't do anything", "grammar", "Double negative: use 'anything' instead of 'nothing'."),
    (r"\bdidn't go nowhere\b", "didn't go anywhere", "grammar", "Double negative: use 'anywhere' instead of 'nowhere'."),
    (r"\bwon't never\b", "will never", "grammar", "Double negative: avoid 'won't never'."),
    (r"\bain't no\b", "is no", "grammar", "Double negative: 'ain't no' creates a double negative."),
    (r"\bnever not\b", "never", "grammar", "Double negative: 'never not' is redundant."),

    # ---- Redundant phrases ----
    (r"\bpast history\b", "history", "word_choice", "'History' already implies the past; 'past history' is redundant."),
    (r"\bend result\b", "result", "word_choice", "'Result' already implies an end; 'end result' is redundant."),
    (r"\bfree gift\b", "gift", "word_choice", "A gift is by definition free; 'free gift' is redundant."),
    (r"\bfuture plans\b", "plans", "word_choice", "Plans are inherently future-oriented; 'future plans' is redundant."),
    (r"\bclose proximity\b", "proximity", "word_choice", "Proximity already means closeness; 'close proximity' is redundant."),
    (r"\bunexpected surprise\b", "surprise", "word_choice", "Surprises are always unexpected; 'unexpected surprise' is redundant."),
    (r"\bbasic fundamentals\b", "fundamentals", "word_choice", "'Fundamentals' are inherently basic; this is redundant."),

    # ---- Punctuation: missing apostrophes ----
    (r"\bDont\b", "Don't", "punctuation", "Missing apostrophe in contraction 'Don't'."),
    (r"\bCant\b", "Can't", "punctuation", "Missing apostrophe in contraction 'Can't'."),
    (r"\bWont\b", "Won't", "punctuation", "Missing apostrophe in contraction 'Won't'."),
    (r"\bIm\b", "I'm", "punctuation", "Missing apostrophe in contraction 'I'm'."),
    (r"\bIts\b(?= (?:a|an|the|not|never|always|very|quite|so|too|also))", "It's", "punctuation", "Missing apostrophe: 'It's' = 'it is'."),
    (r"\bWere\b(?= not| going| doing| running| trying| coming| working)", "We're", "punctuation", "Missing apostrophe: 'We're' = 'we are'."),
    (r"\bTheyre\b", "They're", "punctuation", "Missing apostrophe in 'They're' = 'they are'."),
    (r"\bYoure\b", "You're", "punctuation", "Missing apostrophe in 'You're' = 'you are'."),
    (r"\bShouldnt\b", "Shouldn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bCouldnt\b", "Couldn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bWouldnt\b", "Wouldn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bDidnt\b", "Didn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bHasnt\b", "Hasn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bHavent\b", "Haven't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bIsnt\b", "Isn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bArent\b", "Aren't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bWasnt\b", "Wasn't", "punctuation", "Missing apostrophe in contraction."),
    (r"\bWerent\b", "Weren't", "punctuation", "Missing apostrophe in contraction."),

    # ---- Common spelling (regex-based for case-insensitive matching) ----
    (r"\bthier\b", "their", "spelling", "Common misspelling of 'their'."),
    (r"\bteh\b", "the", "spelling", "Common transposition: 'teh' → 'the'."),
    (r"\bseperate\b", "separate", "spelling", "Common misspelling of 'separate'."),
    (r"\boccured\b", "occurred", "spelling", "Common misspelling of 'occurred'."),
    (r"\bdefinately\b", "definitely", "spelling", "Common misspelling of 'definitely'."),
    (r"\brecieved\b", "received", "spelling", "Common misspelling: 'i before e except after c'."),
    (r"\bassigment\b", "assignment", "spelling", "Common misspelling of 'assignment'."),
    (r"\btomorow\b", "tomorrow", "spelling", "Common misspelling of 'tomorrow'."),
    (r"\bcomming\b", "coming", "spelling", "Common misspelling: double-m is wrong."),
    (r"\bwierd\b", "weird", "spelling", "Common misspelling of 'weird'."),
    (r"\benviroment\b", "environment", "spelling", "Common misspelling of 'environment'."),
    (r"\bgrammer\b", "grammar", "spelling", "Common misspelling of 'grammar'."),
    (r"\bneccessary\b", "necessary", "spelling", "Common misspelling of 'necessary'."),
    (r"\bpriviledge\b", "privilege", "spelling", "Common misspelling of 'privilege'."),
    (r"\bwether\b", "whether", "spelling", "Common misspelling of 'whether'."),
    (r"\balot\b", "a lot", "spelling", "'A lot' is two words."),
    (r"\brecieve\b", "receive", "spelling", "Misspelling: 'i before e except after c'."),
    (r"\bbeleive\b", "believe", "spelling", "Common misspelling of 'believe'."),
    (r"\bacheive\b", "achieve", "spelling", "Common misspelling of 'achieve'."),
]


def _find_all_positions(text: str, pattern: str) -> List[Tuple[int, int, str]]:
    """Return list of (start, end, matched_text) for all regex matches."""
    results = []
    for m in re.finditer(pattern, text, flags=re.IGNORECASE):
        results.append((m.start(), m.end(), m.group(0)))
    return results


def _apply_rule_based_grammar(text: str):
    corrected = text
    issues = []
    seen_spans = set()  # avoid overlapping error spans

    for pattern, replacement, category, reason in GRAMMAR_RULES:
        for m in re.finditer(pattern, corrected, flags=re.IGNORECASE):
            start, end = m.start(), m.end()
            original_match = m.group(0)

            # Resolve correct casing for replacement
            if original_match[0].isupper():
                rep = replacement[0].upper() + replacement[1:]
            else:
                rep = replacement

            # Skip if we already have an overlapping error
            span_key = (start, end)
            if span_key in seen_spans:
                continue
            seen_spans.add(span_key)

            issues.append({
                "original": original_match,
                "corrected": rep,
                "confidence": 0.92,
                "reason": reason,
                "category": category,
                "start": start,
                "end": end,
            })

        # Apply replacement to corrected text (affects subsequent positions — do last)
        corrected = re.sub(pattern, lambda m: (
            m.group(0)[0].upper() + replacement[1:]
            if m.group(0)[0].isupper() else replacement
        ), corrected, flags=re.IGNORECASE)

    # Clean up whitespace
    corrected = re.sub(r"\s+", " ", corrected).strip()
    corrected = re.sub(r"\s+([.,!?;:])", r"\1", corrected)

    return corrected, issues


def _build_fallback_result(text: str, mode: str):
    code_fixed_text, code_issues = _apply_code_syntax_fixups(text)
    corrected_text, issues = _apply_rule_based_grammar(code_fixed_text)

    # Word-level spell check with position tracking
    errors = issues[:]
    corrected_parts: List[str] = []

    offset = 0
    for m in re.finditer(r"[A-Za-z]+(?:'[A-Za-z]+)?|[^A-Za-z\s]+|\s+", corrected_text):
        token = m.group(0)
        token_start = m.start()
        token_end = m.end()

        if re.fullmatch(r"\s+", token) or re.fullmatch(r"[^A-Za-z\s]+", token):
            corrected_parts.append(token)
            continue

        original = token
        fixed, category = _apply_word_fix(token, mode)

        if fixed != original and category:
            already_reported = any(
                e.get("start") is not None and e["start"] <= token_start < e["end"]
                for e in errors
            ) or any(e["original"].lower() == original.lower() for e in errors)

            if not already_reported:
                errors.append({
                    "original": original,
                    "corrected": fixed,
                    "confidence": 0.9,
                    "reason": "Common spelling correction for this writing mode.",
                    "category": category,
                    "start": token_start,
                    "end": token_end,
                })
        corrected_parts.append(fixed)

    final_text = "".join(corrected_parts)

    # Merge code issues (if not already present)
    for issue in code_issues:
        if not any(e["original"] == issue["original"] for e in errors):
            errors.append(issue)

    return CorrectionResponse(
        original=text,
        corrected=final_text,
        errors=errors,
        total_errors=len(errors),
        profile_matches=[],
    )


def _extract_ollama_json(raw: str):
    cleaned = raw.strip()
    if "```" in cleaned:
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            cleaned = fenced.group(1)
    if not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start:end + 1]
    return json.loads(cleaned)


async def _call_ollama(text: str, mode: str, language: str, known):
    if not OLLAMA_ENABLED:
        raise RuntimeError("Ollama is disabled.")

    memory = "\n".join(
        f"{x['original']} -> {x['corrected']} ({x['count']} times)" for x in known
    ) or "No previous mistakes."

    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "format": "json",
        "messages": [{
            "role": "user",
            "content": (
                "You are SpellSense AI. Correct grammar, spelling, and tone while preserving meaning. "
                f"Mode: {mode}\nLanguage: {language}\nKnown mistakes:\n{memory}\n\nText:\n{text}\n\n"
                "Return a JSON object with exactly these keys: corrected and errors. "
                "Each error must contain original, corrected, confidence, reason, category, start (int), end (int). "
                "Use category values from [spelling, grammar, punctuation, word_choice]. "
                "start and end are character offsets in the original text."
            )
        }],
    }

    request = urllib.request.Request(
        f"{OLLAMA_BASE_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=OLLAMA_TIMEOUT) as response:
            body = response.read().decode("utf-8")
    except Exception as exc:
        raise RuntimeError(f"Ollama is unavailable: {exc}") from exc

    data = json.loads(body)
    raw = data.get("message", {}).get("content", "")
    parsed = _extract_ollama_json(raw)
    corrected = parsed.get("corrected")
    errors = parsed.get("errors") or []
    if not isinstance(corrected, str):
        raise ValueError("Ollama response did not include a valid corrected string.")
    if not isinstance(errors, list):
        raise ValueError("Ollama response did not include a valid errors array.")

    return CorrectionResponse(
        original=text,
        corrected=corrected,
        errors=errors,
        total_errors=len(errors),
        profile_matches=[],
    )


def get_engine_status():
    if OLLAMA_ENABLED:
        try:
            request = urllib.request.Request(
                f"{OLLAMA_BASE_URL}/api/tags",
                headers={"Content-Type": "application/json"},
                method="GET",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.status == 200:
                    return "ollama"
        except Exception:
            pass
    return "fallback"


async def correct_text(text, mode, language, known, use_local_model=True):
    if use_local_model and OLLAMA_ENABLED:
        try:
            result = await _call_ollama(text, mode, language, known)
            result.engine = "ollama"
            return result
        except Exception:
            pass

    try:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if api_key and api_key.startswith("sk"):
            client = get_openai_client()
            memory = "\n".join(
                f"{x['original']} -> {x['corrected']} ({x['count']} times)" for x in known
            ) or "No previous mistakes."
            response = await client.responses.create(
                model=MODEL,
                instructions=SYSTEM,
                input=f"Mode: {mode}\nLanguage: {language}\nKnown mistakes:\n{memory}\n\nText:\n{text}",
                text={"format": {"type": "json_schema", "name": "spelling_correction", "strict": True, "schema": SCHEMA}},
            )
            data = json.loads(response.output_text)
            return CorrectionResponse(
                original=text,
                corrected=data["corrected"],
                errors=data["errors"],
                total_errors=len(data["errors"]),
                profile_matches=[],
                engine="openai",
            )
    except Exception:
        pass

    result = _build_fallback_result(text, mode)
    result.engine = "fallback"
    return result
