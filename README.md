# Release Notes Generator from Commits (AI-43)

**Live app:** <https://release-notes-generator-u7xv6rkwa6wfbstvkgngxk.streamlit.app/>

## Problem and dataset
Turns a commit history CSV into user release notes and a technical changelog.
Dataset: synthetic, created by `generate_data.py` (`data/commits.csv`, includes merge commits, vague messages and a chores-only release v1.3.0).

## Run
    pip install -r requirements.txt
    cp .env.example .env    # add your key
    streamlit run app.py

## AI workflow and prompts
1. pandas validates, filters by tag and drops merge commits.
2. Links, ticket IDs and secret-like text are redacted before any prompt.
3. `prompts/classify_v2.txt` classifies commits (JSON, batches of 25).
4. `prompts/user_notes.txt` writes notes for features and fixes.
5. `prompts/changelog.txt` writes the technical changelog.
6. Items with unknown hashes are removed; commits missing from the changelog are added from the CSV.

Only hash, message and category are sent. All counts are computed with pandas.

## Model
`openai/gpt-oss-120b` through the Groq API (change with `GROQ_MODEL`).

## Test results, improvement and re-test
See `test-log.md` (created by `python run_tests.py`). <summarise pass/fail and whether v2 helped>

## Responsible AI checks
- No real personal or confidential data.
- User notes are redacted and every item is traceable to a commit.
- A valid hash does not prove the wording is accurate: a human should compare each note with its commit before publishing.
