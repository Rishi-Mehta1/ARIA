"""Secrets validation and configuration warnings for startup auditing."""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from core.config import get_settings


def audit_secrets() -> dict[str, object]:
    """Return a startup secrets audit with pass/fail status, issues, and warnings."""
    warnings: list[str] = []

    try:
        settings = get_settings()
        missing = settings.validate_all_secrets()
    except ValidationError as exc:
        missing = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()]
        return {
            "passed": False,
            "missing": missing,
            "warnings": warnings,
            "summary": f"{len(missing)} secret(s) failed validation",
        }

    if settings.OPENROUTER_MODEL == "openai/gpt-oss-120b:free":
        warnings.append(
            "OPENROUTER_MODEL is still the default free model; choose a production model before go-live"
        )

    if settings.APP_ENV == "production" and settings.LOG_LEVEL == "DEBUG":
        warnings.append("APP_ENV is production while LOG_LEVEL is DEBUG; logs may leak sensitive data")

    storage_path = Path(settings.LOCAL_STORAGE_PATH)
    project_root = Path.cwd().resolve()
    resolved_storage = (project_root / storage_path).resolve() if not storage_path.is_absolute() else storage_path.resolve()
    if settings.APP_ENV == "production" and project_root in resolved_storage.parents:
        warnings.append(
            "LOCAL_STORAGE_PATH is inside the project directory; use an absolute external path in production"
        )

    passed = len(missing) == 0
    summary = "All secrets valid" if passed else f"{len(missing)} secret(s) failed validation"

    return {
        "passed": passed,
        "missing": missing,
        "warnings": warnings,
        "summary": summary,
    }
