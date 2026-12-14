# Test log

Model: openai/gpt-oss-120b  
Run: 2026-12-14 12:22

| Test | Result | Note |
|---|---|---|
| 1 empty file rejected | PASS |  |
| 2 wrong columns rejected | PASS |  |
| 3 feature classified | PASS |  |
| 4 fix classified | PASS |  |
| 5 docs classified | PASS |  |
| 6 chore classified | PASS |  |
| 7 all note hashes are real | PASS |  |
| 8 no links or ticket IDs in user notes | PASS |  |
| 9 vague 'fix' left out of user notes | PASS |  |
| 10 chores-only release has no user items | PASS |  |
| 11 merge commits dropped | PASS |  |

## Prompt change (classify v1 to v2)
v1: 6/8, v2: 8/8
Conclusion: v2 helped.
