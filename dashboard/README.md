# VISIONASSIST — React Dashboard

## Overview

This folder contains the web dashboard foundation for VISIONASSIST.

Task: M1-W1-T3 — Create React Dashboard Architecture and Shared API Client

Owner: Member 1 — Mobile, Streaming & Dashboard

The dashboard is designed to display live Android camera video, session status,
stored multimedia frames, and previous questions and answers.

This task implements the frontend foundation only. Real video subscription
and backend data integration are planned for later tasks.

## Technology Stack

- React with TypeScript
- Vite
- React Router
- TanStack Query
- Native fetch API
- Vitest
- React Testing Library
- ESLint
- npm

## Requirements

- Node.js and npm
- A modern web browser

The project was developed using Node.js 24.16.0 and npm 11.13.0.

## Installation

Open a terminal in the dashboard folder:

    cd dashboard

Install the dependencies:

    npm install

## Start the Dashboard

Run:

    npm run dev

Open the local address shown by Vite, normally:

    http://localhost:5173/

## Dashboard Pages

| URL | Page | Current behavior |
|---|---|---|
| / | Overview | Displays the no-active-session state |
| /live | Live Stream | Displays a disconnected camera placeholder |
| /frames | Frame Timeline | Displays a no-frames state |
| /questions | Q&A History | Displays a no-questions state |

The pages are accessible through the shared dashboard navigation.

No fake video, AI answers, or stored database records are displayed.

## Project Structure

    src/
      app/
        App.tsx
        router.tsx
        providers.tsx
      api/
        client.ts
        errors.ts
      components/
        LoadingState.tsx
        EmptyState.tsx
        ErrorState.tsx
        ConnectionState.tsx
      features/
        overview/
        live/
        frames/
        questions/
      hooks/
      types/
        api.ts
      tests/

## Shared API Client

The shared API client is located at:

    src/api/client.ts

It uses the native fetch API and centralizes:

- API base URL configuration
- The /api/v1 URL prefix
- Request headers
- JSON response parsing
- HTTP error handling
- Network failure handling

All future dashboard requests should use this shared client instead of
calling fetch directly from page presentation components.

The API error utilities are in:

    src/api/errors.ts

## API Environment Configuration

The example configuration is stored in:

    .env.example

The frontend uses:

    VITE_API_BASE_URL=http://localhost:8000

Create a local .env file when a backend URL is available.

The environment variable must not contain API signing credentials or
other server secrets because Vite frontend variables are exposed
to the browser bundle.

Backend integration has not been completed in this task.

## TypeScript API Models

Provisional frontend models are organized in:

    src/types/api.ts

They cover:

- Session
- Frame
- Question
- Answer
- ServiceStatus
- ApiError

Identifiers are modeled as UUID strings, timestamps as ISO-8601 UTC
strings, and supported language codes as en and fr.

Exact API response fields must be confirmed with Member 3's
approved OpenAPI specification before real integration.

## Shared UI Components

- LoadingState: communicates loading progress.
- EmptyState: explains when no records exist.
- ErrorState: displays a failure and optional retry action.
- ConnectionState: displays the current streaming state.

These components are reusable across dashboard features.

## Validation Commands

Check TypeScript:

    npm run typecheck

Run ESLint:

    npm run lint

Run automated tests:

    npm run test

Build for production:

    npm run build

Preview a production build:

    npm run preview

## Automated Testing

Vitest and React Testing Library are configured with jsdom.

Current automated tests cover:

- Four dashboard routes and navigation
- Loading, empty, error and connection components
- Shared API URL prefixing
- HTTP error handling
- Network failure handling
- Invalid API path rejection

At the latest completed test run, 15 tests passed across 4 test files.

These tests simulate backend responses. They do not constitute
an end-to-end integration test with FastAPI or LiveKit.

## Accessibility and Responsive Design

The dashboard includes:

- Semantic header, navigation, main and footer elements
- Accessible page headings
- Text-based connection states
- Visible keyboard focus styles
- Responsive navigation for narrower screens
- Understandable loading, empty and error messages

Keyboard navigation was manually verified using Tab, Shift+Tab and Enter. Screen-reader verification remains outstanding.

## Security

Production dependency audit:

    npm audit --omit=dev

The production dependency audit returned zero known vulnerabilities
during the local Task 3 security check.

The full npm audit reported 12 moderate findings associated with
the development dependency tree. These remain under review.

Do not use breaking dependency upgrades without testing.

Do not commit backend secrets or hardcode credentials into
frontend environment files.

## Future Integration

Later tasks will connect:

- The React dashboard to an authorized LiveKit video subscription
- Session status to Member 3's FastAPI backend
- Frame Timeline to real stored multimedia records
- Q&A History to real backend question and answer records

Member 3 owns session authorization and the backend API contract.
Member 2 owns vision processing and frame metadata.

The dashboard must not invent permanent API contracts independently.

## Git Workflow

Task branch:

    feature/m1-w1-t3-dashboard-foundation

The branch is based on develop.

Commit and push changes to the Task 3 feature branch only.

Team review and merging are handled according to the agreed sprint workflow.

## Sprint 1 Final Verification Addendum

### Shared API Contract

The frontend types in src/types/api.ts have been updated to match the
documented example structures in docs/contracts/API_CONTRACT.md.

Contract version: 1.0.0-draft.
Contract status: Proposed; formal team approval is pending.

The models include:

- Backend-generated session identifiers and scoped LiveKit credentials
- Protected viewer-token responses
- Frames with OCR regions and detected objects
- Question lifecycle states and answer evidence references
- Separate camera-stream, vision-worker and AI-service health states
- The standard nested API error format
- Cursor-based pagination response types

Five additional automated tests check representative contract-shaped
TypeScript fixtures and the nested error-message parser.

These tests do not verify a running backend, runtime response schemas,
authentication, or formal contract approval.

### Automated Verification

The latest local validation passed:

- npm run typecheck
- npm run lint
- npm run test: 15 passing tests across 4 files
- npm run build: successful production build

### Keyboard Accessibility

Manual testing confirmed that:

- Tab reaches the dashboard navigation links
- Shift+Tab moves keyboard focus backward
- Enter opens the selected page
- Focus styling is visible

Screen-reader testing has not yet been performed.

### Responsive Layout

The dashboard was visually inspected at desktop and narrower widths.
At 375px, the final browser screenshot showed the complete header,
navigation and Overview content.

The browser reported:

- document.documentElement.clientWidth: 375
- document.documentElement.scrollWidth: 375

An initial narrow-preview clipping issue was resolved after resetting
browser zoom and using Fit in the developer-tools emulator.

The 320px layout was also visually verified with the header, navigation, and Overview content fitting inside the simulated screen.

### Production Security Checks

The following additional checks returned no matching results:

- Git tracking check for .env, .env.local, .env.production,
  and .env.development
- Production-dist scan for PEM private-key headers, sk_live_ prefixes,
  and AWS AKIA-style access-key identifiers

These checks do not guarantee that every possible secret is absent.
Never store backend signing secrets in VITE_ environment variables.

### Remaining Review Dependencies

- Members 1, 2 and 3 must approve the shared API contract.
- Member 3 must publish or confirm the implemented OpenAPI schema.
- Backend and LiveKit integration belongs to dependent later tasks.
- The Task 3 pull request must be reviewed and merged by the team.

Do not claim that placeholder pages display live backend data.
