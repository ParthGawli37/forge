# Technical debt

Known shortcuts, each with the reason it is acceptable now and what would trigger paying it.

| Item | Why it exists | Pay it when | Added |
| --- | --- | --- | --- |
| Integration tests share the migrated database; no per-test rollback | No tables yet | M4 adds the first tables (planned there) | M2 |
| Uvicorn startup logs are plain text, app logs JSON | Minor | Choosing hosting / log shipping (M22) | M2 |
| Rate limiting will be in-process | One backend instance | A second instance is deployed | Plan |
| Postgres row-level security not used | Complexity for one developer | Before any enterprise tenant, or after M21 review | Plan |
| No license file (all rights reserved by default) | Open question for Parth | Before any external sharing | M1 |
| Frontend uses oxlint, not ESLint | Vite template default | A needed rule is missing in oxlint | M1 |
