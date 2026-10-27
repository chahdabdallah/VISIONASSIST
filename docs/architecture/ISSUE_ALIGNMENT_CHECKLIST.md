# GitHub issue alignment checklist (manual GitHub updates required)

Repository ZIP files cannot update GitHub issues, Project board custom fields, blockers or assignees. Apply these checks to the live issues and avoid silently rewriting the already-approved work.

- [ ] **Member 1 issues #2–#16:** ensure LiveKit configuration lives in `infra/livekit/`, mobile in `mobile/`, dashboard in `dashboard/`; mark necessary intra-member dependencies in GitHub. Dependencies involving Member 3 must be added once Member 3's issue numbers exist.
- [ ] **Member 2 issue #17:** create `vision/` structure with separated light repository imports and heavy model/stream imports; Python 3.11 candidate and version checkpoint gate.
- [ ] **Member 2 issue #18:** worker uses Member 3's authorized start/stop mechanism; Member 1 provides real LiveKit server and phone camera track. Add formal cross-member blockers once those issues exist.
- [ ] **Member 2 issue #19:** use root `database/` and the shared Member 3 SQLAlchemy base/Alembic revision chain, not `backend/app/db/`; the initial sessions migration must precede visual FK migration.
- [ ] **Member 2 issues #20–#24:** implementations live under root `vision/`; ensure selected and stored frames can be supplied as actual images to Member 3's VLM (not OCR-only evidence).
- [ ] **Member 2 issue #25:** use Member 3's backend and lightweight Python retrieval interfaces, no second public backend; add the matching Member 3 backend/AI and Member 1 dashboard blockers after those issue IDs exist.
- [ ] **Member 2 issue #26:** align question-evidence FK deletion and expired-image behavior with `INTEGRATION_DECISIONS.md`.
- [ ] **Member 2 issue #28:** include optional enhancement #27 in evaluation dependency or explicitly separate optional tests; assess mandatory search quality.
- [ ] **Member 2 issues #29–#31:** final acceptance, documentation and release depend on integrated Members 1/3 components, not only Member 2 tasks.
- [ ] **Member 3 tasks (to create):** include Sprint 1 DB foundation, session/token API and trusted worker dispatch; Sprint 2 secured endpoints plus STT/VLM/TTS model compatibility; Sprint 3 evidence-grounded bilingual Q&A; Sprint 4 authorization/deletion/load/answer accuracy and user feedback; Sprint 5 full acceptance/docs/demo.
- [ ] **All issues:** standardize `vision/`, `database/`, `backend/app/`, `mobile/`, `dashboard/`, `infra/livekit/` ownership. Avoid contradictory legacy references. Keep one migration history and require clean-DB migration tests.
- [ ] **Board:** identify actual assignees, sprint, estimated effort, P0 dependencies and a shared final presentation lead.
