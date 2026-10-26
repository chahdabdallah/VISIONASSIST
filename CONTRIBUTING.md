# Development Rules

1. One owner per issue. Review across owners for shared APIs, database migrations or streaming changes.
2. Branch off latest `develop`: `git switch develop && git pull && git switch -c feature/m2-w2-t3-ocr-persistence`.
3. Do not push directly to `main` or `develop`. Open a PR targeting `develop`.
4. Issue must state objective, scope, dependencies, expected files, acceptance tests and evidence.
5. PR must link issue, describe changes, list tests run, identify API/database/config impacts, and obtain a teammate review. On free private repositories this may be a team rule rather than an enforced GitHub rule.
6. API schemas are maintained by Member 3; database migrations by Member 2; LiveKit client configuration by Member 1. A cross-boundary edit needs approval from affected owner(s).
7. Do not create duplicate STT, frame retrieval, or persistence implementations in different modules.
8. Keep secrets only in ignored local `.env` files. Commit `.env.example` with placeholders. Do not add private camera recordings, identifiable people, model weights, database dumps, or tokens.
9. Every PR must pass relevant unit/contract/integration tests. A task is Done only once merged, verified, and documented.
10. Agree on revisions to interfaces through a PR updating the contract documents first (or together with code), including migration impact.

## Responsibility map
- Member 1: Flutter mobile, browser dashboard, publisher/viewer WebRTC integrations.
- Member 2: image processing, server-side video subscriber, OCR, detection, embeddings, database and retention.
- Member 3: FastAPI, access credentials, speech recognition, VLM, answer generation, TTS and backend orchestration.

## Branches and release
`main` is demo-ready; `develop` is the shared integration branch. Releases merge tested `develop` into `main` after full demo regression and are tagged.
