"""Run Task 52 regressions with guarded isolated DB and no app workers."""
from contextlib import asynccontextmanager, redirect_stderr, redirect_stdout
import json
from pathlib import Path
import sys

from backend.scripts.benchmark_authenticated_e2e import safe_database


def main():
    output = Path(sys.argv[1]).resolve()
    if not output.is_dir() or (output / "regression_output.txt").exists():
        raise SystemExit("Supply an existing benchmark directory without regression output.")
    safe_database()
    from sqlalchemy import text
    from database.session import get_engine
    with get_engine().connect() as db:
        assert db.scalar(text("SELECT current_database()")) == "visionassist_migration_test"
    from backend.app.main import app
    @asynccontextmanager
    async def no_workers(application):
        yield
    app.router.lifespan_context = no_workers
    import pytest
    arguments = [
        "backend/tests/test_m3_w4_t3_dataset.py",
        "backend/tests/test_m3_w4_t3_scoring.py",
        "backend/tests/test_m3_w4_t3_speech.py",
        "backend/tests/test_m3_w4_t3_performance.py",
        "backend/tests/test_m3_w4_t3_ambiguous_intent.py",
        "backend/tests/test_m3_w4_t3_vlm_validation.py",
        "backend/tests/test_auth_api.py",
        "backend/tests/test_question_upload_api.py",
        "backend/tests/test_question_audio_api.py",
        *sys.argv[2:],
        "-v", "-rs", "--tb=short",
        "--basetemp=" + str(output / "pytest_tmp"),
    ]
    with (output / "regression_output.txt").open("x", encoding="utf-8") as log:
        with redirect_stdout(log), redirect_stderr(log):
            result = int(pytest.main(arguments))
    (output / "regression_result.json").write_text(json.dumps(dict(exit_code=result, arguments=arguments), indent=2), encoding="utf-8")
    print("Regression exit code:", result)
    print("Log:", output / "regression_output.txt")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
