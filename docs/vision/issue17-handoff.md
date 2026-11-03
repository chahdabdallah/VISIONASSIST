# Issue #17 — Member 1 / Member 3 integration sign-off

**Member 1:** Confirm LiveKit room naming and lifecycle; camera publisher role, video track source/format, timestamp semantics, disconnect/reconnect ownership; Android/React remain Member 1 owned.

**Member 3:** Confirm backend-issued token/identity and session authorization; UUID session/frame keys; UTC timestamps; PostgreSQL 16 + pgvector VECTOR(384) schema and migrations owner; server-side evidence storage, retention and API response/error contracts.

**Member 2:** Confirms vision-side dataclasses and interfaces; no shared backend or streaming infrastructure was changed by this ticket.

Use GitHub PR review or issue comments for sign-off. Do not state approval until each teammate has actually confirmed.

- [ ] Member 1 reviewed and accepted streaming contract — link: ______
- [ ] Member 3 reviewed and accepted session/database/API contract — link: ______
- [ ] Fresh-environment verification passed — evidence log: ______
- [ ] License and hardware measurements reviewed — link: ______
- [ ] PR reviewed and merged to develop — link: ______
