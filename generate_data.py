"""Creates the synthetic dataset data/commits.csv."""
import hashlib
import random

import pandas as pd

random.seed(43)
F = ["feat: add dark mode to settings", "feat: add CSV export for reports", "feat: add password reset by email",
     "feat: add search filter on orders page", "feat: add profile photo upload", "feat: add weekly summary email",
     "feat: add two-factor login", "feat: add bulk delete for notifications"]
X = ["fix: crash when uploading empty file", "fix: wrong total on invoice page", "fix: login button unresponsive on mobile",
     "fix: date shown in wrong timezone", "fix: duplicate emails sent on signup", "fix",
     "fix: search returns deleted items PROJ-214", "fix: session expires too early https://tickets.example.com/T-88"]
I = ["perf: speed up dashboard loading", "improve: clearer error messages on checkout",
     "perf: cache product list query", "improve: better keyboard navigation in forms"]
D = ["docs: update README setup steps", "docs: add API usage examples", "docs: fix typo in contributing guide"]
C = ["chore: bump pandas version", "ci: add lint step to pipeline", "chore: remove unused imports",
     "test: add unit tests for invoice totals", "refactor: split auth module", "update"]
M = ["Merge branch 'develop' into main", "Merge pull request #42 from team/feature"]

mixed = F + X + I + D + C
plan = {"v1.0.0": random.sample(mixed, 28) + M, "v1.1.0": random.sample(mixed, 27) + M,
        "v1.2.0": ["fix", F[0], X[6], X[7]] + random.sample(I + D + C + F[1:], 18) + M,
        "v1.3.0": C[:5] * 2 + M}  # chores only
rows, day = [], pd.Timestamp("2026-01-05")
for tag, messages in plan.items():
    for message in messages:
        day += pd.Timedelta(days=random.randint(0, 2))
        rows.append({"commit_hash": hashlib.sha1(f"{tag}{len(rows)}".encode()).hexdigest()[:7],
                     "author": random.choice(["dev_asha", "dev_ravi", "dev_meena", "dev_john"]),
                     "date": day.date(), "message": message,
                     "files_changed": random.randint(1, 12), "release_tag": tag})
pd.DataFrame(rows).to_csv("data/commits.csv", index=False)
print(len(rows), "rows written")
