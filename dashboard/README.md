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

At the latest completed test run, 10 tests passed.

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

Further keyboard and assistive-technology verification is required
before full accessibility acceptance.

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
