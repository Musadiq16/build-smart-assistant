# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 8: the rulebook search (RAG).

RAG means Retrieval-Augmented Generation. When a homeowner asks how Build Smart works ("when
can I hire?", "is a site visit free?"), the agent first RETRIEVES the right sections of the
Build Smart rulebook (knowledge/build_smart_rules.md), and Gemini then writes the answer from
those sections only. If nothing in the rulebook is close enough, the tool says so, and the
agent says the rulebook does not cover it instead of answering from memory.

One search, step by step:
  1. Sections  The rulebook is split at every "## " heading. One section is one chunk: a title,
               an id, a source (a part of the app design, the app's Terms and Conditions, the project
               owner or an assistant rule), sample questions and the text.
  2. Words     BM25 keyword search scores each section by the important words it shares with
               the question. It needs no internet, so it always works.
  3. Meaning   Gemini embeddings (gemini-embedding-001) turn the question and every section into
               vectors (lists of 768 numbers). Cosine similarity finds sections that mean the same
               thing in other words ("is a site visit free?" finds "no extra fee").
  4. Combine   Reciprocal rank fusion merges the two rankings into one (hybrid search).
  5. Keep      The 3 best sections among those whose words or meaning are close enough.
               If none is, the result says "not found".

The section vectors are saved in knowledge/index.json together with a fingerprint of each
section's text, so only a changed section is embedded again. If Gemini embeddings cannot be
reached, the keyword search still answers, and the error path records it (search_fallback).

Commands:
  uv run rag.py --build                 embed the rulebook and save knowledge/index.json
  uv run rag.py --search "a question"   show the sections a question finds, with their scores
  uv run rag.py --list                  list the sections
"""
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

import error_path
import orders   # marks what is said to Gemini only
import safe_files

load_dotenv()
KNOWLEDGE_DIR = Path(os.environ.get("BUILD_SMART_KNOWLEDGE", Path(__file__).parent / "knowledge"))
RULEBOOK_FILE = "build_smart_rules.md"
INDEX_FILE = "index.json"

EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "gemini-embedding-001")
DIMENSIONS = 768                 # 768 of the model's 3072 numbers: much smaller, nearly as good
DOCUMENT_TASK = "RETRIEVAL_DOCUMENT"
QUERY_TASK = os.environ.get("RAG_QUERY_TASK", "QUESTION_ANSWERING")
TOP_K = 3
RRF_K = 60                       # the usual constant of reciprocal rank fusion
# A section is kept only if its words OR its meaning are close enough to the question.
# The keyword limit was set on the offline eval set (test_rules.py, version 8). The meaning limit
# was set from the live eval (rag_eval.py, 5 Dec 2026): right sections scored from 0.64 (lowest
# 5%), out-of-scope questions at most 0.55, so 0.60 sits between them.
MIN_WORDS_SCORE = float(os.environ.get("RAG_MIN_WORDS", "0.14"))
MIN_MEANING_SCORE = float(os.environ.get("RAG_MIN_SCORE", "0.60"))
# A second or third section must not be far behind the best one: at least half its word score,
# or a meaning score at most 0.06 below it. Otherwise it is left out, so Gemini reads less noise.
RELATIVE_WORDS = 0.5
MEANING_GAP = 0.06
MAX_QUESTION = 300               # characters
EMBED_PAUSE_SECONDS = 600        # after a failure, use keywords only for 10 minutes
# Gemini's free plan allows about 100 embedding requests a minute, and each text in a call counts
# as one. Bulk embedding (rag.py --build, rag_eval.py) stays under it; a live question never waits.
EMBED_BATCH = 50                 # texts per call
EMBED_PER_MINUTE = 85            # bulk: texts sent in any 60 seconds (under 90)
EMBED_RETRIES = 3                # bulk: after a 429, wait and try again up to 3 times
EMBED_RETRY_WAIT = 60            # seconds
BM25_K1, BM25_B = 1.5, 0.75


# ---------- 1. the sections ----------

@dataclass
class Section:
    id: str
    title: str
    source: str
    questions: list[str]
    text: str
    words: list[str] = field(default_factory=list)

    def embed_text(self) -> str:
        """What is embedded: the title, the sample questions and the text."""
        return f"{self.title}\n{' | '.join(self.questions)}\n{self.text}"

    def fingerprint(self) -> str:
        data = f"{EMBED_MODEL}|{DIMENSIONS}|{DOCUMENT_TASK}|{self.embed_text()}"
        return hashlib.sha256(data.encode("utf-8")).hexdigest()[:16]

    def shown(self) -> dict:
        """What Gemini and the screen see: never the sample questions."""
        return {"id": self.id, "section": self.title, "source": self.source, "text": self.text}


def tidy(lines: list[str]) -> str:
    """Join the wrapped lines of a section: one line per paragraph, one line per '- ' item."""
    out, new_line = [], True
    for line in lines:
        line = line.strip()
        if not line:
            new_line = True
        elif new_line or line.startswith("- "):
            out.append(line)
            new_line = False
        else:
            out[-1] += " " + line
    return "\n".join(out)


def parse_rulebook(text: str) -> list[Section]:
    """Split the rulebook into sections. A broken section stops with a clear message."""
    sections, seen = [], set()
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        lines = block.strip().splitlines()
        title, fields, body = lines[0].strip(), {}, []
        for number, line in enumerate(lines[1:], 1):
            m = re.match(r"^(id|source|questions):\s*(.*)$", line)
            if m and not body:
                fields[m[1]] = m[2].strip()
            elif line.strip() or body:
                body = lines[number:]
                break
        missing = [k for k in ("id", "source", "questions") if not fields.get(k)]
        if missing:
            raise ValueError(f"Rulebook section '{title}' has no {', '.join(missing)} line.")
        if fields["id"] in seen:
            raise ValueError(f"Two rulebook sections have the id '{fields['id']}'.")
        seen.add(fields["id"])
        text_part = tidy(body)
        if not text_part:
            raise ValueError(f"Rulebook section '{title}' has no text.")
        questions = [q.strip() for q in fields["questions"].split("|") if q.strip()]
        sections.append(Section(fields["id"], title, fields["source"], questions, text_part))
    if not sections:
        raise ValueError("The rulebook has no sections (no '## ' headings).")
    return sections


# ---------- 2. words: BM25 keyword search ----------

STOP_WORDS = set("""
a an the is are am was were be been being do does did done i me my mine we us our you your he she
it its they them their this that these those what which who whom whose when where why how can could
will would shall should may might must have has had having of to in on at for from by with about as
into than then so if or and but not no yes there here any some all much many more most very just
only also get got please tell want need know let like one ever still again after before whether
happen happens happened happening thing things way something anything sir madam ok okay
don doesn didn isn aren wasn weren won haven hasn couldn wouldn shouldn
hai hain hay ka ki ke ko se mein main mai kya kia mujhe muje mera meri mere aap ap apna apni apne
ho hun hoon hu sakta sakti sakte karun karna karni kar karo do de dein den ye yeh woh wo is us to
bhi aur ya nahi nahin na kaun kon konsa kis kab kaise kaisay kese kyun kyon kiun kitna kitni kitne
kahan jab agar phir tou toh hota hoti hote hoga hogi wala wali wale raha rahi rahe ga gi ge tak
""".split())

# Roman Urdu words, and a few English ones, mapped to the English words the rulebook uses.
SAME_AS = {
    "fees": "fee", "paise": "pay", "paisay": "pay", "money": "pay", "payment": "pay",
    "payments": "pay", "kharcha": "cost", "kharch": "cost",
    "qeemat": "cost", "keemat": "cost", "lagat": "cost", "price": "cost", "charge": "cost",
    "charges": "cost", "paid": "pay", "ghanta": "hour", "ghante": "hour", "ghantay": "hour",
    "din": "day", "waqt": "time", "baje": "time", "bajay": "time", "bje": "time", "timing": "time",
    "timings": "time", "ghar": "house", "makan": "house", "makaan": "house",
    "home": "house", "dukaan": "shop", "dukan": "shop", "naqsha": "design", "mulaqat": "meeting",
    "mulakat": "meeting", "milna": "meeting", "jawab": "reply", "respond": "reply",
    "mana": "reject", "inkar": "reject", "manzoor": "accept", "qabool": "accept",
    "qubool": "accept", "kabool": "accept", "khatam": "finish", "mansookh": "cancel",
    "tabdeel": "change", "badalna": "change", "muahida": "agreement", "muaahida": "agreement",
    "moahida": "agreement", "contract": "agreement", "thekedar": "contractor",
    "thekidar": "contractor", "thekaydar": "contractor", "sariya": "steel", "sarya": "steel",
    "tasweer": "photo", "tasveer": "photo", "tasaveer": "photo", "picture": "photo",
    "muft": "free", "baat": "talk", "zaban": "language", "zubaan": "language",
    "answer": "reply", "decline": "reject", "refuse": "reject", "deny": "reject",
    "switch": "move", "transfer": "move", "bargain": "negotiable", "negotiate": "negotiable", "discount": "negotiable",
    "kaam": "work", "tajurba": "experience", "tajruba": "experience", "dhoondna": "find",
    "dhoondun": "find", "dhundna": "find", "talash": "find", "search": "find", "chunna": "choose",
    "chunun": "choose", "chunoon": "choose", "select": "choose", "pick": "choose", "band": "lock",
    "locked": "lock", "intezar": "wait", "mahina": "month", "mahine": "month", "saal": "year",
    "bhejna": "send", "bhej": "send", "bhejun": "send", "dobara": "again", "mehfooz": "safe",
    "secure": "safe", "visitor": "visit", "inspection": "visit", "naya": "new", "purana": "old",
    "mobile": "phone", "whatsapp": "phone", "emails": "email", "rank": "best",
    "recommend": "best", "suggest": "best", "top": "best", "statuses": "status",
}

SUFFIXES = ("ications", "ication", "ations", "ation", "ating", "ated", "ates", "ate", "ings", "ing", "ies", "ied",
            "able", "ment", "al", "ed", "es", "s")


def stem(word: str) -> str:
    """A small stemmer: 'hiring', 'hire' and 'hired' all become 'hir', so they match."""
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:        # replies -> reply
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith("ss"):   # professionals -> professional
        word = word[:-1]
    for suffix in SUFFIXES:
        rest = len(word) - len(suffix)
        if word.endswith(suffix) and rest >= (4 if suffix in ("ate", "al", "ment") else 3):
            word = word[:rest] + ("y" if suffix in ("ies", "ied", "ication", "ications") else "")
            break
    if len(word) > 3 and word.endswith("e"):
        word = word[:-1]
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiou":
        word = word[:-1]
    return word


# The same map for the stemmed forms, so "answers" and "answered" also become "reply".
SAME_AS_STEMS = {stem(k): stem(v) for k, v in SAME_AS.items() if stem(k) != stem(v)}


def words_of(text: str) -> list[str]:
    """The important words of a text, in the form the search compares."""
    out = []
    for word in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if word in STOP_WORDS or len(word) < 2:
            continue
        w = stem(SAME_AS.get(word, word))
        out.append(SAME_AS_STEMS.get(w, w))
    return out


class Keywords:
    """BM25 over the sections. score() gives a share from 0 to 1 of the question's weight."""

    def __init__(self, sections: list[Section]):
        self.docs = [s.words for s in sections]
        self.n = len(self.docs)
        self.avg = sum(len(d) for d in self.docs) / max(self.n, 1)
        counts = {}
        for doc in self.docs:
            for w in set(doc):
                counts[w] = counts.get(w, 0) + 1
        self.idf = {w: math.log((self.n - c + 0.5) / (c + 0.5) + 1) for w, c in counts.items()}
        self.unknown_idf = math.log((self.n + 0.5) / 0.5 + 1)   # a word no section has

    def scores(self, question: str) -> list[float]:
        terms = set(words_of(question))
        if not terms:
            return [0.0] * self.n
        most = sum(self.idf.get(t, self.unknown_idf) * (BM25_K1 + 1) for t in terms)
        out = []
        for doc in self.docs:
            total, length = 0.0, len(doc)
            for t in terms:
                tf = doc.count(t)
                if tf:
                    norm = BM25_K1 * (1 - BM25_B + BM25_B * length / self.avg)
                    total += self.idf[t] * tf * (BM25_K1 + 1) / (tf + norm)
            out.append(total / most)
        return out


# ---------- 3. meaning: Gemini embeddings ----------

class EmbeddingsUnavailable(Exception):
    """Gemini embeddings could not be used (no key, busy, limit used up, no internet)."""


def unit(vector: list[float]) -> list[float]:
    """Scale a vector to length 1, so the cosine is a plain dot product (Gemini asks for this
    when fewer than 3072 numbers are kept)."""
    size = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / size for v in vector]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def is_rate_limit(error: Exception) -> bool:
    """A 429 for the per-minute limit. A used-up daily limit is not one: waiting will not help."""
    text = str(error)
    if "PerDay" in text or "per day" in text.lower():
        return False
    return getattr(error, "code", None) == 429 or "429" in text or "RESOURCE_EXHAUSTED" in text


class GeminiEmbedder:
    """
    Turns texts into vectors with Gemini. kind is 'document' or 'query'.

    bulk=False (the live app): any error is raised at once, so the keyword search answers
    without waiting. bulk=True (rag.py --build, rag_eval.py): at most EMBED_PER_MINUTE texts in
    any 60 seconds, and after a 429 it waits EMBED_RETRY_WAIT seconds and tries again, up to
    EMBED_RETRIES times. clock, sleep and say can be replaced in tests (no real waiting).
    """
    model = EMBED_MODEL

    def __init__(self, client=None, bulk=False, clock=time.monotonic, sleep=time.sleep, say=None):
        self.client = client
        self.bulk = bulk
        self.clock, self.sleep = clock, sleep
        self.say = say or (lambda text: print(text, flush=True))
        self.sent = []               # (time, number of texts) of each call, for the per-minute limit

    def sent_last_minute(self) -> int:
        now = self.clock()
        self.sent = [(t, n) for t, n in self.sent if now - t < 60]
        return sum(n for _, n in self.sent)

    def room_for(self, wanted: int, done: int, total: int) -> int:
        """Bulk: wait until the last minute has room, then say how many texts to send now."""
        room = EMBED_PER_MINUTE - self.sent_last_minute()
        if room <= 0:
            wait = max(self.sent[0][0] + 60 - self.clock(), 0.1)
            self.say(f"  Waiting {wait:.0f} seconds for Gemini's per-minute limit ({done} of {total} texts done)...")
            self.sleep(wait)
            room = EMBED_PER_MINUTE - self.sent_last_minute()
        return max(1, min(wanted, room))

    def call(self, texts: list[str], task: str, types):
        """One embed_content call. Bulk: a 429 is retried after a wait, up to EMBED_RETRIES times."""
        tries = 1 + (EMBED_RETRIES if self.bulk else 0)
        for attempt in range(1, tries + 1):
            self.sent.append((self.clock(), len(texts)))
            try:
                return self.client.models.embed_content(
                    model=self.model, contents=texts,
                    config=types.EmbedContentConfig(task_type=task, output_dimensionality=DIMENSIONS))
            except Exception as e:
                if attempt == tries or not is_rate_limit(e):
                    raise
                self.say(f"  Gemini says the per-minute limit is used up (429). Waiting {EMBED_RETRY_WAIT} "
                         f"seconds, then trying again ({attempt} of {EMBED_RETRIES})...")
                self.sleep(EMBED_RETRY_WAIT)

    def available(self) -> bool:
        # BUILD_SMART_EMBEDDINGS=off: the offline tests never call Gemini, even with a key in .env.
        if os.environ.get("BUILD_SMART_EMBEDDINGS", "on").lower() == "off":
            return False
        return self.client is not None or bool(os.environ.get("GEMINI_API_KEY"))

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        if not self.available():
            raise EmbeddingsUnavailable("embeddings are off (BUILD_SMART_EMBEDDINGS=off)"
                                        if os.environ.get("BUILD_SMART_EMBEDDINGS", "on").lower() == "off"
                                        else "GEMINI_API_KEY is not set")
        from google import genai
        from google.genai import types
        if self.client is None:
            from google.genai import types as genai_types   # phase 9a (P27): the same time limit as a call of the chat
            self.client = genai.Client(http_options=genai_types.HttpOptions(timeout=30 * 1000))
        task = DOCUMENT_TASK if kind == "document" else QUERY_TASK
        vectors = []
        try:
            while len(vectors) < len(texts):
                size = min(EMBED_BATCH, len(texts) - len(vectors))
                if self.bulk:
                    size = self.room_for(size, len(vectors), len(texts))
                part = texts[len(vectors):len(vectors) + size]
                got = [unit(list(e.values)) for e in self.call(part, task, types).embeddings]
                if len(got) != len(part):
                    break
                vectors += got
        except Exception as e:
            raise EmbeddingsUnavailable(f"{type(e).__name__}: {str(e)[:200]}") from e
        if len(vectors) != len(texts):
            raise EmbeddingsUnavailable(f"asked for {len(texts)} vectors, got {len(vectors)}")
        return vectors


def read_index(folder: Path) -> dict:
    try:
        data = json.loads((folder / INDEX_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if data.get("model") != EMBED_MODEL or data.get("dimensions") != DIMENSIONS:
        return {}   # another model's vectors cannot be compared with this one's
    return data.get("sections") or {}


def write_index(folder: Path, vectors: dict) -> None:
    data = {"model": EMBED_MODEL, "dimensions": DIMENSIONS, "document_task": DOCUMENT_TASK,
            "note": "Made by rag.py from build_smart_rules.md. Not secret; rebuilt when a section changes.",
            "sections": {sid: {"fingerprint": v["fingerprint"], "vector": [round(x, 6) for x in v["vector"]]}
                         for sid, v in sorted(vectors.items())}}
    try:   # phase 5: a temporary file, then one replace, so a write cut off halfway keeps the old index
        safe_files.write_text(folder / INDEX_FILE, json.dumps(data, separators=(",", ":")))
    except OSError:
        pass   # a read-only folder: the vectors still work for this run


# ---------- 4 and 5. the rulebook search ----------

class Rulebook:
    """The sections, the keyword search and the section vectors, ready to search."""

    def __init__(self, folder: Path = None, embedder=None):
        self.folder = Path(folder or KNOWLEDGE_DIR)
        self.sections = parse_rulebook((self.folder / RULEBOOK_FILE).read_text(encoding="utf-8"))
        for s in self.sections:
            s.words = words_of(s.title) * 2 + words_of(" ".join(s.questions)) + words_of(s.text)
        self.keywords = Keywords(self.sections)
        self.embedder = embedder if embedder is not None else GeminiEmbedder()
        self.vectors = {}            # id -> {"fingerprint", "vector"} for sections that are up to date
        self.query_cache = {}        # (query task, question) -> vector
        self.paused_until = 0.0
        self.lock = threading.Lock()
        saved = read_index(self.folder)
        for s in self.sections:
            if s.id in saved and saved[s.id].get("fingerprint") == s.fingerprint():
                self.vectors[s.id] = saved[s.id]

    def missing(self) -> list[Section]:
        return [s for s in self.sections if s.id not in self.vectors]

    def build(self) -> int:
        """Embed every section that has no up-to-date vector. Returns how many were embedded."""
        with self.lock:
            todo = self.missing()
            if not todo:
                return 0
            vectors = self.embedder.embed([s.embed_text() for s in todo], "document")
            for s, v in zip(todo, vectors):
                self.vectors[s.id] = {"fingerprint": s.fingerprint(), "vector": v}
            write_index(self.folder, self.vectors)
            return len(todo)

    def prepare_queries(self, questions: list[str]) -> None:
        """Embed the questions not seen before, together (the eval sends its 137 at once)."""
        todo = list(dict.fromkeys(q for q in questions if (QUERY_TASK, q) not in self.query_cache))
        if todo:
            for q, v in zip(todo, self.embedder.embed(todo, "query")):
                self.query_cache[(QUERY_TASK, q)] = v
            while len(self.query_cache) > 500:      # keep the memory small in a long-running app
                self.query_cache.pop(next(iter(self.query_cache)))

    def meaning_scores(self, question: str):
        """Cosine score per section (None for a section with no vector), or None if embeddings
        cannot be used now. A failure is recorded once, then keywords are used for 10 minutes."""
        if time.time() < self.paused_until or not self.embedder.available():
            return None
        import limits   # phase 6, here: limits imports tools, and tools imports this module
        import spending
        try:
            if self.missing():
                self.build()
            new = (QUERY_TASK, question) not in self.query_cache
            if new:
                limits.before_search()   # phase 6: counted in its own daily limit, apart from the chat's calls
            self.prepare_queries([question])
            if new:
                spending.add_search(EMBED_MODEL, question)   # its tokens, for the cost on the paid plan
            query = self.query_cache[(QUERY_TASK, question)]
        except limits.LimitReached:
            return None   # phase 6: today's searches (the app's or this account's) are used up: keywords only, no pause
        except EmbeddingsUnavailable as e:
            self.paused_until = time.time() + EMBED_PAUSE_SECONDS
            error_path.record("search_fallback", f"Rulebook search could not use Gemini embeddings: {e}",
                              "Fixed by the agent: the keyword search answered instead.", saved=False,
                              needs_team=False)
            return None
        return [cosine(query, self.vectors[s.id]["vector"]) if s.id in self.vectors else None
                for s in self.sections]

    def search(self, question: str, top_k: int = TOP_K) -> dict:
        """
        The sections that answer the question, best first, each with its scores:
        {"found": bool, "mode": "hybrid" or "keywords", "results": [(section, words, meaning)]}.
        """
        words = self.keywords.scores(question)
        meaning = self.meaning_scores(question)
        ranked_words = sorted(range(len(self.sections)), key=lambda i: -words[i])
        fused = {i: 1 / (RRF_K + rank + 1) for rank, i in enumerate(ranked_words) if words[i] > 0}
        if meaning is not None:
            have = [i for i in range(len(self.sections)) if meaning[i] is not None]
            for rank, i in enumerate(sorted(have, key=lambda i: -meaning[i])):
                fused[i] = fused.get(i, 0) + 1 / (RRF_K + rank + 1)
        order = sorted(fused, key=lambda i: -fused[i])

        best_words = max(words, default=0.0)
        best_meaning = max((m for m in meaning or [] if m is not None), default=None)

        def close(i: int) -> bool:
            """Close enough to the question, and not far behind the best section."""
            by_words = words[i] >= MIN_WORDS_SCORE and words[i] >= RELATIVE_WORDS * best_words
            by_meaning = (meaning is not None and meaning[i] is not None and meaning[i] >= MIN_MEANING_SCORE
                          and meaning[i] >= best_meaning - MEANING_GAP)
            return by_words or by_meaning

        # Close enough first, then the best 3 of those: a section that is close by its words is not
        # pushed out by sections that are only high in the other ranking.
        kept = [i for i in order if close(i)][:top_k]
        return {"found": bool(kept), "mode": "hybrid" if meaning is not None else "keywords",
                "best_words": round(best_words, 3),
                "best_meaning": None if best_meaning is None else round(best_meaning, 3),
                "results": [(self.sections[i], round(words[i], 3),
                             None if meaning is None or meaning[i] is None else round(meaning[i], 3))
                            for i in kept]}


_book = None
_book_stamp = None
_book_lock = threading.Lock()


def rulebook() -> Rulebook:
    """The rulebook, read once and read again when its file changes (an edit while the app runs)."""
    global _book, _book_stamp
    path = KNOWLEDGE_DIR / RULEBOOK_FILE
    stamp = path.stat().st_mtime_ns
    with _book_lock:
        if _book is None or stamp != _book_stamp:
            _book, _book_stamp = Rulebook(KNOWLEDGE_DIR), stamp
        return _book


def use(book: Rulebook) -> None:
    """Use this rulebook from now on (the tests give one with a pretend embedder)."""
    global _book, _book_stamp
    _book, _book_stamp = book, (book.folder / RULEBOOK_FILE).stat().st_mtime_ns


# ---------- the agent's tool ----------

FOUND_NOTE = ("Answer only from these sections, in the homeowner's language. Use the section that "
              "answers the question and ignore any that do not. Add no rule, number or step that is "
              "not written here. Describe the rules as general steps (for example 'after you send a "
              "hire request, the architect reviews it'), never as if something just happened.")
NOT_FOUND = ("The Build Smart rulebook has no section about this. Tell the homeowner the rulebook "
             "does not cover it, do not answer from general knowledge, and say what you can help "
             "with instead.")


def rules_and_fees(question: str) -> dict:
    """The tool: search the rulebook and give Gemini the sections to answer from."""
    question = " ".join(str(question or "").split())
    if not question:
        return {"ok": False, "error": "The question is missing. " + orders.order(
            "Call rules_and_fees with the homeowner's question in English.")}
    if len(question) > MAX_QUESTION:
        return {"ok": False, "error": f"The question is longer than {MAX_QUESTION} characters. "
                                      "Ask it again in one short sentence."}
    found = rulebook().search(question)
    if not found["found"]:
        return {"ok": True, "found": False, "sections": [], "message": orders.order(NOT_FOUND, skip=1)}
    return {"ok": True, "found": True, "sections": [s.shown() for s, _, _ in found["results"]],
            "search": "keywords and meaning" if found["mode"] == "hybrid" else "keywords only",
            "note": orders.order(FOUND_NOTE)}


def sources_of(events: list[dict]) -> list[dict]:
    """The rulebook sections an answer used (for the screen), each once, in order."""
    out, seen = [], set()
    for event in events or []:
        if event.get("name") != "rules_and_fees":
            continue
        for s in (event.get("result") or {}).get("sections") or []:
            if s.get("id") not in seen:
                seen.add(s.get("id"))
                out.append(s)
    return out


# ---------- the commands ----------

def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("--build", "--search", "--list"):
        print(__doc__.split("Commands:")[1].rstrip())
        return 1
    book = Rulebook(KNOWLEDGE_DIR, embedder=GeminiEmbedder(bulk=argv[0] == "--build"))
    if argv[0] == "--list":
        for s in book.sections:
            state = "embedded" if s.id in book.vectors else "not embedded"
            print(f"{s.id:24} {s.title}  ({state})")
        print(f"\n{len(book.sections)} sections, {len(book.vectors)} embedded with {EMBED_MODEL}.")
        return 0
    if argv[0] == "--build":
        try:
            n = book.build()
        except EmbeddingsUnavailable as e:
            print(f"Could not embed the rulebook: {e}")
            print("Check GEMINI_API_KEY in .env. The keyword search still works without it.")
            return 1
        print(f"{n} section(s) embedded, {len(book.sections) - n} already up to date. "
              f"Saved {KNOWLEDGE_DIR / INDEX_FILE} ({EMBED_MODEL}, {DIMENSIONS} numbers per section).")
        return 0
    question = " ".join(argv[1:])
    found = book.search(question)
    print(f"Question: {question}\nSearch: {found['mode']}  (keep a section if words >= {MIN_WORDS_SCORE} "
          f"or meaning >= {MIN_MEANING_SCORE})\n")
    if not found["found"]:
        print("Not found: no section is close enough.")
    for s, words, meaning in found["results"]:
        print(f"- {s.title}  [{s.id}]  words {words}" + (f", meaning {meaning}" if meaning is not None else ""))
        print(f"  source: {s.source}")
    return 0


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    sys.exit(main(sys.argv[1:]))
