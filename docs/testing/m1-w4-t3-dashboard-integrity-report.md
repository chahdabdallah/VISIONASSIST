# Member 1, Sprint 4, Task 3: Dashboard integrity and privacy

## Implemented behavior checked in code

- Dashboard API data remains scoped by session in the React Query keys and protected requests use the current bearer token.
- Session identity changes and the new Forget session control clear protected query cache; the Live page tears down the subscriber and clears its local credentials when the dashboard identity is forgotten or replaced.
- Protected frame/audio viewers fetch media with authorization, use temporary object URLs, and revoke those URLs on cleanup; they do not place protected media in persistent browser storage.
- Frame/question history verifies returned records belong to the selected session, presents missing/deleted media as unavailable, and supports paginated history.
- Timestamps are parsed from backend ISO timestamps and formatted for the user's local browser timezone.

## Automated verification

Dashboard tests include frame history, question history, live viewer behavior, navigation, and a session-context test asserting protected cache cleanup on account/session changes. Verification passed: 31 dashboard tests, lint, and production build. Vite reports an existing large JavaScript chunk (about 928 kB); it is a warning, not a build failure.

## Integrated acceptance still required

Not run here: use the real database and phone to confirm ownership filtering, switch between two authorized sessions, delete/expire an evidence frame while the dashboard is open, and verify the old image is removed and no other user's evidence is visible. No database/device result is claimed here.
