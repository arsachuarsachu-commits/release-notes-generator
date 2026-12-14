"""Data handling (pandas), Groq calls and validation of AI output."""
import json
import re
from pathlib import Path

import pandas as pd

REQUIRED = ["commit_hash", "author", "date", "message", "files_changed", "release_tag"]
CATEGORIES = ["Feature", "Fix", "Improvement", "Docs", "Chore"]
DEFAULT_MODEL = "openai/gpt-oss-120b"
PROMPT_DIR = Path(__file__).parent / "prompts"
BATCH = 25
VAGUE = {"fix", "fixes", "fixed", "update", "updates", "changes", "wip", "misc", "stuff",
         "bug", "bugfix", "bug fix", "minor", "tweak", "tweaks", "cleanup"}
SENSITIVE = re.compile(
    r"https?://\S+"                                   # any link (incl. tickets)
    r"|\b[A-Z]{2,}-\d+\b"                             # ticket IDs such as PROJ-123
    r"|\b(?:gsk|sk|ghp|AKIA)[_-]?[A-Za-z0-9]{10,}\b"  # common key formats
    r"|(?i:password|token|secret|api[_-]?key)\s*[=:]\s*\S+")


class AIError(Exception):
    """Raised when the model output cannot be used."""


def load_commits(source):
    try:
        df = pd.read_csv(source, dtype=str)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError):
        raise ValueError("The file is empty or is not a valid CSV.")
    df.columns = df.columns.str.strip().str.lower()
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"Wrong file. Missing columns: {', '.join(missing)}")
    df = df[REQUIRED].dropna(subset=["commit_hash", "message", "release_tag"]).copy()
    for col in ("commit_hash", "message", "release_tag"):
        df[col] = df[col].str.strip()
    df = df[(df["commit_hash"] != "") & (df["message"] != "")]
    if df.empty:
        raise ValueError("The CSV has no usable commit rows.")
    df["files_changed"] = pd.to_numeric(df["files_changed"], errors="coerce").fillna(0).astype(int)
    return df.drop_duplicates(subset="commit_hash").reset_index(drop=True)


def version_key(tag):
    return [int(n) for n in re.findall(r"\d+", tag)]


def filter_release(df, tag):
    release = df[df["release_tag"] == tag]
    is_merge = release["message"].str.match(r"(?i)merge\b")
    return release[~is_merge].reset_index(drop=True), int(is_merge.sum())


def redact(text):
    return SENSITIVE.sub("[removed]", text)


def is_vague(message):
    text = re.sub(r"^\w+(\(.*?\))?!?:\s*", "", message.lower()).strip(" .!")
    return text in VAGUE or len(text) < 4


def make_llm(api_key, model):
    from groq import Groq
    client = Groq(api_key=api_key, max_retries=4, timeout=60)

    def llm(system, payload):
        reply = client.chat.completions.create(
            model=model, temperature=0.2, max_completion_tokens=6000,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": json.dumps(payload)}])
        return reply.choices[0].message.content

    return llm


def ask_json(llm, prompt_file, rows, key):
    """Call the model (one retry) and return the list found under `key`."""
    system = (PROMPT_DIR / prompt_file).read_text(encoding="utf-8")
    for _ in range(2):
        try:
            data = json.loads(llm(system, {"commits": rows}))
            if isinstance(data[key], list):
                return [x for x in data[key] if isinstance(x, dict)]
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    raise AIError("The AI returned invalid output twice. Please try again.")


def rows_for(df, columns):
    rows = df[columns].to_dict("records")
    for row in rows:
        row["message"] = redact(row["message"])
    return rows


def classify(llm, commits, prompt_file="classify_v2.txt"):
    labels = {}
    for start in range(0, len(commits), BATCH):
        rows = rows_for(commits.iloc[start:start + BATCH], ["commit_hash", "message"])
        for item in ask_json(llm, prompt_file, rows, "items"):
            if item.get("category") in CATEGORIES:
                labels[str(item.get("commit_hash"))] = item["category"]
    out = commits.copy()
    out["category"] = out["commit_hash"].map(labels)
    unlabelled = int(out["category"].isna().sum())
    out["category"] = out["category"].fillna("Chore")
    return out, unlabelled


def validate_items(items, allowed):
    """Keep only items whose hashes ALL exist in the allowed commits."""
    good, rejected, used = [], 0, set()
    for item in items:
        hashes = item.get("hashes")
        text = str(item.get("text", "")).strip()
        if text and isinstance(hashes, list) and hashes and all(str(h) in allowed for h in hashes):
            hashes = [str(h) for h in hashes]
            good.append({"text": redact(text), "hashes": hashes, "category": allowed[hashes[0]]})
            used.update(hashes)
        else:
            rejected += 1
    return good, rejected, used


def to_markdown(title, items, headings):
    lines = [f"# {title}", ""]
    for category, heading in headings.items():
        group = [i for i in items if i["category"] == category]
        if group:
            lines += [f"## {heading}", ""]
            lines += [f"- {i['text']} ({', '.join('`' + h + '`' for h in i['hashes'])})" for i in group]
            lines.append("")
    return "\n".join(lines)


def category_counts(classified):
    return classified["category"].value_counts().reindex(CATEGORIES, fill_value=0)


def generate(llm, commits, tag):
    warnings = []
    classified, unlabelled = classify(llm, commits)
    if unlabelled:
        warnings.append(f"{unlabelled} commit(s) were not classified by the AI and were marked Chore.")

    # User notes: features and fixes only, never vague messages
    wanted = classified[classified["category"].isin(["Feature", "Fix"])]
    vague = wanted["message"].map(is_vague).astype(bool)
    if vague.any():
        warnings.append(f"Vague commits left out of user notes: {', '.join(wanted[vague]['commit_hash'])}")
    wanted = wanted[~vague]
    user_items = []
    if not wanted.empty:
        allowed = dict(zip(wanted["commit_hash"], wanted["category"]))
        items = ask_json(llm, "user_notes.txt", rows_for(wanted, ["commit_hash", "message", "category"]), "items")
        user_items, rejected, used = validate_items(items, allowed)
        if rejected:
            warnings.append(f"Removed {rejected} user note(s) with missing or invalid hashes.")
        if set(allowed) - used:
            warnings.append(f"Review: not covered in user notes: {', '.join(sorted(set(allowed) - used))}")

    # Technical changelog: every commit must appear
    allowed = dict(zip(classified["commit_hash"], classified["category"]))
    tech_items = []
    for start in range(0, len(classified), BATCH):
        batch = classified.iloc[start:start + BATCH]
        items = ask_json(llm, "changelog.txt", rows_for(batch, ["commit_hash", "message", "category"]), "items")
        good, rejected, _ = validate_items(items, {h: allowed[h] for h in batch["commit_hash"]})
        tech_items += good
        if rejected:
            warnings.append(f"Removed {rejected} changelog item(s) with invalid hashes.")
    used = {h for i in tech_items for h in i["hashes"]}
    for row in classified[~classified["commit_hash"].isin(used)].itertuples():
        tech_items.append({"text": redact(row.message), "hashes": [row.commit_hash], "category": row.category})

    user_md = to_markdown(f"What's new in {tag}", user_items, {"Feature": "New features", "Fix": "Fixes"})
    if not user_items:
        user_md += "\nThere are no user-facing features or fixes in this release.\n"
    tech_md = to_markdown(f"Changelog {tag}", tech_items, {c: c for c in CATEGORIES})
    return {"classified": classified, "user_items": user_items, "tech_items": tech_items,
            "user_md": user_md, "tech_md": tech_md, "warnings": warnings}
