# Authorized live viewer — Sprint 1 integration

**Owner:** Member 1 (React). **API dependency:** Member 3's `POST /api/v1/sessions/{id}/viewer-token`.

## Local setup

From `dashboard/`, use `npm ci` to install the committed lockfile; the LiveKit client is already declared. Configure the backend private worker command as documented in `backend/README.md` before creating a session. Start FastAPI on `127.0.0.1:8000`, LiveKit on port 7880, and run `npm run dev` to start Vite's proxied API frontend at `http://localhost:5173`.

If `dashboard/.env` defines `VITE_API_BASE_URL`, it must be the dashboard origin (e.g. `http://localhost:5173`) for the Vite development proxy. Do not put passwords or signing secrets in `.env`, `.env.local` or any `VITE_` variable.

## Authentication and test steps

1. Obtain a backend **user login** JWT from the existing `POST /api/v1/auth/login` route. This is **not** a LiveKit token.
2. Use an existing, **owned**, live backend session UUID. `POST /api/v1/sessions` creates one (and gives the phone camera its own scoped publisher JWT).
3. Open `/live`; enter session UUID and backend login JWT; press **Connect viewer**.
4. Verify the viewer receives the real Android camera track. Keep Python subscribed at the same time and confirm its `frames_received` counter is still increasing.
5. Stop the Android camera; the viewer should return to **Waiting for the phone camera**. Restart the camera and verify video returns.
6. Press Disconnect or leave the page and verify the browser viewer unsubscribes.
7. Deny access using another user's backend JWT; the backend must refuse issuance (404). A stopped session must also be refused (409).

No fake video is shown and there is no viewer-side publication of microphone/camera. Login credentials are not persisted in browser local storage. Avoid screenshots revealing either token.

## Scope and known limitations

- The frontend *does not* create sessions or start the Python worker; those are Package 1 and Package 3 responsibilities.
- Vite proxy is development-only. Production needs a same-origin `/api/v1` reverse proxy or explicit backend CORS approval.
- You cannot use the old manually generated camera token in place of backend login. Viewer token issuance checks session ownership, so the UUID must exist in the backend database.
- The coordinated backend requests worker and LiveKit-room cleanup. Poll status after stopping; only `stopped` confirms both acknowledgments. Live teardown verification is still pending.
- No browser integration test against physical LiveKit/phone has been run by this patch author. The newly added Vitest tests mock LiveKit and check only API/interaction behavior.
