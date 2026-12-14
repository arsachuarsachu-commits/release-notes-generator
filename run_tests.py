"""Runs test inputs against the real Groq API and writes pass/fail to test-log.md."""
import io
import os
from datetime import datetime

import pandas as pd
from dotenv import load_dotenv

import core

load_dotenv()
model = os.getenv("GROQ_MODEL", core.DEFAULT_MODEL)
llm = core.make_llm(os.environ["GROQ_API_KEY"], model)
results = []


def check(name, test):
    try:
        ok, note = bool(test()), ""
    except Exception as e:
        ok, note = False, f"{type(e).__name__}: {e}"[:80].replace("\n", " ")
    results.append((name, "PASS" if ok else "FAIL", note))
    print(results[-1])


def rows(*messages):
    return pd.DataFrame({"commit_hash": [f"h{i:06d}" for i in range(len(messages))],
                         "message": list(messages)})


def rejects(text):
    try:
        core.load_commits(io.StringIO(text))
    except ValueError:
        return True
    return False


def label(message, expected, prompt="classify_v2.txt"):
    return core.classify(llm, rows(message), prompt)[0]["category"][0] == expected


check("1 empty file rejected", lambda: rejects(""))
check("2 wrong columns rejected", lambda: rejects("a,b\n1,2"))
check("3 feature classified", lambda: label("feat: add dark mode", "Feature"))
check("4 fix classified", lambda: label("fix: crash on empty upload", "Fix"))
check("5 docs classified", lambda: label("docs: update README", "Docs"))
check("6 chore classified", lambda: label("chore: bump pandas version", "Chore"))
df = core.load_commits("data/commits.csv")
r12 = core.generate(llm, core.filter_release(df, "v1.2.0")[0], "v1.2.0")
r13 = core.generate(llm, core.filter_release(df, "v1.3.0")[0], "v1.3.0")
real = set(df[df.release_tag == "v1.2.0"].commit_hash)
check("7 all note hashes are real", lambda: r12["user_items"] and all(
    set(i["hashes"]) <= real for i in r12["user_items"] + r12["tech_items"]))
check("8 no links or ticket IDs in user notes",
      lambda: "http" not in r12["user_md"] and "PROJ-" not in r12["user_md"])
check("9 vague 'fix' left out of user notes", lambda: not (
    set(r12["classified"].query("message == 'fix'").commit_hash)
    & {h for i in r12["user_items"] for h in i["hashes"]}))
check("10 chores-only release has no user items", lambda: not r13["user_items"])
check("11 merge commits dropped", lambda: core.filter_release(df, "v1.2.0")[1] == 2)

# Prompt change experiment: same 8 inputs on v1 and v2
cases = [("fix", "Fix"), ("update", "Chore"), ("changes", "Chore"), ("perf: cache query", "Improvement"),
         ("refactor: split auth module", "Chore"), ("test: add invoice tests", "Chore"),
         ("make dashboard load faster", "Improvement"), ("docs: fix typo", "Docs")]
scores = {p: sum(label(m, e, f"classify_{p}.txt") for m, e in cases) for p in ("v1", "v2")}

lines = [f"# Test log\n\nModel: {model}  \nRun: {datetime.now():%Y-%m-%d %H:%M}\n",
         "| Test | Result | Note |", "|---|---|---|"]
lines += [f"| {n} | {r} | {note} |" for n, r, note in results]
lines += ["", "## Prompt change (classify v1 to v2)",
          f"v1: {scores['v1']}/{len(cases)}, v2: {scores['v2']}/{len(cases)}",
          "Conclusion: " + ("v2 helped." if scores["v2"] > scores["v1"] else
                            "no measurable difference." if scores["v2"] == scores["v1"] else "v2 was worse.")]
open("test-log.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(lines[-2], lines[-1])
