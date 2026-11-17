> **Integration note:** The validation counts below are Member 3's original
> branch report. In the current integrated checkout, the focused M3-W4 security,
> reliability, evaluation, and existing answer-pipeline suites were rerun: 270
> passed and 1 skipped. Piper's real voice-model run still needs a device/local
> model check; the automated subprocess tests use controlled workers.

# M3-W4-T2 — Harden AI Service Reliability

## Objective
Improve AI service reliability through bounded processing,
safe failure handling, worker monitoring, subprocess isolation,
and recovery validation.

## Implemented

### AI Pipeline Reliability
- Added bounded VLM response handling.
- Added maximum TTS output size protection.
- Added bounded audio buffering.
- Added worker health monitoring and exponential polling backoff.
- Added safe empty-speech handling.

### TTS Isolation
- Runs Piper synthesis in a separate process.
- Applies a 180-second synthesis deadline.
- Terminates unresponsive child processes.
- Propagates cancellation and maps synthesis failures to safe error codes.

### Runtime Limits Helper
- Added reusable stage timeout, retry, concurrency, and metric functionality.
- Currently unit-tested but not wired into every production AI stage.

### Recovery
- Verified PostgreSQL-backed worker leases and expired-job reconciliation.
- Verified concurrent claim protection and duplicate submission prevention.
- Preserved existing recovery state transitions.

## Validation

- New reliability tests: 30 passed.
- PostgreSQL recovery tests: 21 passed.
- Windows full backend suite: 289 passed, 277 skipped.
- Linux backend suite: 549 passed, 11 failed, 2 errors, 4 skipped.
- Linux failures/errors originate from the Windows-only msvcrt dependency in the existing worker coordinator.
- Python compilation: passed.
- Git diff whitespace check: passed.

## Limitations
- Real English/French Piper voice-model execution was not validated because the required models were unavailable locally.
- BoundedStageRunner is not integrated into all production stages.
- Windows tests skipped PostgreSQL cases without TEST_DATABASE_URL.
- Linux full-suite execution is limited by existing Windows-specific worker coordination code.
- Native subprocess descendants and real-model resource use have not been independently validated.

## Conclusion
The implemented reliability changes pass their targeted automated tests and PostgreSQL recovery checks. Full production reliability and real-model end-to-end operation remain subject to further validation.
