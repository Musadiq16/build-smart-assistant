# Build Smart AI Assistant. Copyright (c) 2026 Musadiq Saeed. All rights reserved, see LICENSE. BSAA-MS-2026
"""
Build Smart AI Assistant, version 8: how good is the rulebook search?

rag_eval_questions.csv holds 167 questions, written apart from the rulebook's own sample
questions: at least 2 for each of the 60 sections, 19 of them in Roman Urdu, and 13 that the
rulebook must NOT answer (the weather, a joke, a flight, a home loan). For each question it knows
the right section, or "none".

The numbers it prints:
  hit@1        the right section came first
  hit@3        the right section was in the 3 sections Gemini reads
  MRR          mean reciprocal rank: 1 for first place, 1/2 for second, 1/3 for third, else 0
  no answer    out-of-scope questions that correctly found nothing
  extra        sections given besides the right one (less is less noise for Gemini)

Offline (no key): only the keyword search is measured. test_rules.py runs this part.
With GEMINI_API_KEY (uv run rag_eval.py): the rulebook is embedded, and the hybrid search is
measured with two query task types, against the keyword search alone. It also prints the
meaning scores of the right sections and of the out-of-scope questions, and suggests the
meaning limit (RAG_MIN_SCORE). Results go to rag_eval_results.txt.
"""
import csv
import os
import sys
from pathlib import Path

import check_setup

if __name__ == "__main__":
    # Phase 5: a search_fallback error goes only into a temporary copy, never your real learning/ folder.
    check_setup.isolate("rag_eval")
import rag  # noqa: E402  (after the folders are set)

QUESTIONS_FILE = Path(__file__).parent / "rag_eval_questions.csv"
RESULTS_FILE = Path(__file__).parent / "rag_eval_results.txt"


def load_questions() -> list[dict]:
    with open(QUESTIONS_FILE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def evaluate(book: rag.Rulebook, rows: list[dict]) -> dict:
    """Run every question through book.search() and count how well it did."""
    inside = [r for r in rows if r["expected"] != "none"]
    outside = [r for r in rows if r["expected"] == "none"]
    hit1 = hit3 = 0
    rr = extra = 0.0
    misses, wrong_found, best_meaning_right, best_meaning_none = [], [], [], []
    mode = "keywords"
    if book.embedder.available():
        try:   # every question first (a bulk embedder paces the calls), then the searches
            book.prepare_queries([r["question"] for r in rows])
        except rag.EmbeddingsUnavailable:
            pass   # search() then records the failure and uses the keywords
    for r in inside:
        found = book.search(r["question"])
        mode = found["mode"]
        ids = [s.id for s, _, _ in found["results"]]
        if r["expected"] in ids:
            place = ids.index(r["expected"]) + 1
            hit1 += place == 1
            hit3 += 1
            rr += 1 / place
            extra += len(ids) - 1
            right = found["results"][place - 1][2]
            if right is not None:
                best_meaning_right.append(right)
        else:
            misses.append(f"{r['question']}  ->  {ids or 'nothing'} (wanted {r['expected']})")
            extra += len(ids)
    for r in outside:
        found = book.search(r["question"])
        if found["found"]:
            wrong_found.append(f"{r['question']}  ->  {[s.id for s, _, _ in found['results']]}")
        if found["best_meaning"] is not None:
            best_meaning_none.append(found["best_meaning"])
    n = max(len(inside), 1)
    return {"mode": mode, "questions": len(inside), "out_of_scope": len(outside),
            "hit1": hit1 / n, "hit3": hit3 / n, "mrr": rr / n, "extra": extra / n,
            "no_answer": (len(outside) - len(wrong_found)) / max(len(outside), 1),
            "misses": misses, "wrong_found": wrong_found,
            "meaning_right": sorted(best_meaning_right), "meaning_none": sorted(best_meaning_none)}


def line(result: dict, label: str) -> str:
    return (f"{label:34} hit@1 {result['hit1']:.0%}  hit@3 {result['hit3']:.0%}  MRR {result['mrr']:.2f}  "
            f"no answer {result['no_answer']:.0%}  extra {result['extra']:.1f}")


def suggest_limit(right: list[float], none: list[float]) -> str:
    """A meaning limit between the right sections' scores and the out-of-scope scores."""
    if not right or not none:
        return "not enough scores"
    low_right = right[max(0, int(len(right) * 0.05) - 1)]   # the lowest 5% of the right answers
    high_none = max(none)
    if low_right > high_none:
        return f"{(low_right + high_none) / 2:.2f} (right answers from {low_right:.2f}, out of scope up to {high_none:.2f})"
    best, best_ok = None, -1
    for limit in sorted(set(right + none)):
        ok = sum(s >= limit for s in right) + sum(s < limit for s in none)
        if ok > best_ok:
            best, best_ok = limit, ok
    return f"{best:.2f} (the scores overlap; this limit gets the most questions right)"


class KeywordsOnly:
    """An embedder that is never available, to measure the keyword search alone."""
    model = "none"

    def available(self) -> bool:
        return False

    def embed(self, texts, kind):
        raise rag.EmbeddingsUnavailable("keywords only")


def finish(out: list[str], gates: list, save: bool = True) -> int:
    """The quality checks, then the exit code (review fix B7): 1 if any failed, 0 if all passed."""
    passed = sum(ok for _, ok in gates)
    out += ["", "Quality checks:"] + [f"  {'PASS' if ok else 'FAIL'} {title}" for title, ok in gates]
    out.append(f"\n{passed} passed, {len(gates) - passed} failed")
    text = "\n".join(out)
    print(text)
    if save:
        RESULTS_FILE.write_text(text + "\n", encoding="utf-8")
        print(f"\nSaved to {RESULTS_FILE.name}")
    return 0 if passed == len(gates) else 1


def main() -> int:
    # Review fix B7: BUILD_SMART_EXIT_TEST=fail or pass runs one pretend check (no Gemini) and
    # stops, so test_rules.py can test the exit code. Never set it otherwise.
    exit_test = os.environ.get("BUILD_SMART_EXIT_TEST", "")
    if exit_test == "isolation":
        check_setup.pretend_writes()   # phase 5, test_rules.py only: where this script's files go (no Gemini)
    if exit_test:
        return finish(["Rulebook search eval: exit code test"],
                      [("exit code test (review fix B7)", exit_test == "pass")], save=False)
    rows = load_questions()
    out = [f"Rulebook search eval: {len(rows)} questions ({QUESTIONS_FILE.name})", ""]
    words = keywords = evaluate(rag.Rulebook(rag.KNOWLEDGE_DIR, embedder=KeywordsOnly()), rows)
    out.append(line(words, "Keywords only (BM25)"))
    gates = [("keywords: the right section in the top 3 for at least 90%", keywords["hit3"] >= 0.90),
             ("keywords: every out-of-scope question finds nothing", keywords["no_answer"] == 1.0)]
    if not rag.GeminiEmbedder().available():
        out += ["", "No GEMINI_API_KEY: only the keyword search was measured."]
    else:
        # Bulk: under the per-minute limit, and a 429 waits and tries again (rag.GeminiEmbedder).
        book = rag.Rulebook(rag.KNOWLEDGE_DIR, embedder=rag.GeminiEmbedder(bulk=True))
        try:
            built = book.build()
        except rag.EmbeddingsUnavailable as e:
            print(f"Could not embed the rulebook: {e}")
            return 1
        out.append(f"(embedded {built} section(s) with {rag.EMBED_MODEL}; the rest were up to date)")
        default_task, kept = rag.QUERY_TASK, None
        for task in ("QUESTION_ANSWERING", "RETRIEVAL_QUERY"):
            rag.QUERY_TASK = task
            hybrid = evaluate(book, rows)
            if hybrid["mode"] != "hybrid":
                out.append(f"Hybrid with {task}: embeddings failed, see learning/errors.csv")
                continue
            out.append(line(hybrid, f"Hybrid, queries as {task}"))
            if task == default_task:
                kept = hybrid
        rag.QUERY_TASK = default_task
        if kept is None:
            gates.append(("hybrid: Gemini embeddings worked", False))
        else:
            words = kept
            gates += [("hybrid: at least as many right sections in the top 3 as keywords alone",
                       kept["hit3"] >= keywords["hit3"]),
                      ("hybrid: at least 90% of the out-of-scope questions find nothing", kept["no_answer"] >= 0.90)]
            right, none = kept["meaning_right"], kept["meaning_none"]
            out += ["", f"Meaning scores with {default_task} (the default):",
                    f"  right sections: lowest {min(right, default=0):.2f}, "
                    f"middle {right[len(right) // 2] if right else 0:.2f}",
                    f"  out of scope:   highest {max(none, default=0):.2f}",
                    f"  suggested RAG_MIN_SCORE: {suggest_limit(right, none)} (now {rag.MIN_MEANING_SCORE})"]
    if words["misses"]:
        out += ["", "Missed (the right section was not in the top 3):"] + [f"  - {m}" for m in words["misses"]]
    if words["wrong_found"]:
        out += ["", "Answered although out of scope:"] + [f"  - {m}" for m in words["wrong_found"]]
    return finish(out, gates)


if __name__ == "__main__":
    import console
    console.utf8_output()   # phase 5: emoji and Urdu also through a pipe on Windows
    sys.exit(main())
