"""Environment settings. Errors name the variable and never print its value."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from exit_archive.secrets import Secret

__all__ = ["Settings", "SettingsError"]

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
MIN_JOBS, MAX_JOBS, DEFAULT_JOBS = 1, 8, 2
_LINK_ID = re.compile(r"plink_[A-Za-z0-9]{1,250}")
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_EMAIL = re.compile(rf"[A-Za-z0-9._+-]{{1,64}}@(?:{_LABEL}\.)+[A-Za-z]{{2,63}}")
_MAX_EMAIL = 254
_STRIPE_KEY = re.compile(r"(sk|rk)_(test|live)_[A-Za-z0-9]+")


class SettingsError(ValueError):
    """A configuration variable is missing or invalid; the message holds its name only."""


def _bad(name: str, rule: str) -> SettingsError:
    return SettingsError(f"{name} {rule}")


def _parts(name: str, value: str) -> tuple[str, str]:
    """Return (scheme, hostname) of a URL, or raise naming ``name``."""
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises ValueError on a bad port
    except ValueError:
        raise _bad(name, "is not a valid URL") from None
    if parts.username or parts.password or not parts.hostname or any(c.isspace() for c in value):
        raise _bad(name, "is not a valid URL")
    return parts.scheme, parts.hostname


def _optional(environ: Mapping[str, str], name: str) -> str | None:
    value = environ.get(name, "").strip()
    return value or None


def _jobs(environ: Mapping[str, str]) -> int:
    raw = _optional(environ, "MAX_CONCURRENT_JOBS")
    if raw is None:
        return DEFAULT_JOBS
    if not (raw.isascii() and raw.isdigit()) or not MIN_JOBS <= int(raw) <= MAX_JOBS:
        raise _bad("MAX_CONCURRENT_JOBS", f"must be a whole number from {MIN_JOBS} to {MAX_JOBS}")
    return int(raw)


MAX_PROXY_HOPS = 3
DEFAULT_JOBS_RATE_LIMIT = 5


def _proxy_hops(environ: Mapping[str, str]) -> int:
    raw = _optional(environ, "TRUSTED_PROXY_HOPS")
    if raw is None:
        return 0
    if not (raw.isascii() and raw.isdigit()) or int(raw) > MAX_PROXY_HOPS:
        raise _bad("TRUSTED_PROXY_HOPS", f"must be a whole number from 0 to {MAX_PROXY_HOPS}")
    return int(raw)


def _payment_required(environ: Mapping[str, str]) -> bool:
    raw = _optional(environ, "PAYMENT_REQUIRED")
    if raw is None or raw == "true":
        return True
    if raw == "false":
        return False
    raise _bad("PAYMENT_REQUIRED", "must be exactly true or false")


def _link(environ: Mapping[str, str]) -> str | None:
    value = _optional(environ, "STRIPE_PAYMENT_LINK_URL")
    if value is not None and _parts("STRIPE_PAYMENT_LINK_URL", value)[0] != "https":
        raise _bad("STRIPE_PAYMENT_LINK_URL", "must be an https URL")
    return value


def _stripe_key(environ: Mapping[str, str], required: bool) -> Secret | None:
    """Wrap ``STRIPE_SECRET_KEY``; a publishable (pk_) or malformed key is rejected by name."""
    value = _optional(environ, "STRIPE_SECRET_KEY")
    if value is None:
        if required:
            raise _bad("STRIPE_SECRET_KEY", "is required when PAYMENT_REQUIRED is true")
        return None
    if not _STRIPE_KEY.fullmatch(value):
        raise _bad("STRIPE_SECRET_KEY", "must be a Stripe secret or restricted key (sk_/rk_)")
    return Secret(value)


def _link_id(environ: Mapping[str, str], required: bool) -> str | None:
    value = _optional(environ, "STRIPE_PAYMENT_LINK_ID")
    if value is None:
        if required:
            raise _bad("STRIPE_PAYMENT_LINK_ID", "is required when PAYMENT_REQUIRED is true")
        return None
    if not _LINK_ID.fullmatch(value):
        raise _bad("STRIPE_PAYMENT_LINK_ID", "must be a Stripe Payment Link id")
    return value


def _support_email(environ: Mapping[str, str]) -> str | None:
    """A plain address only, so nothing can reach the mailto: href beyond one recipient."""
    value = _optional(environ, "SUPPORT_EMAIL")
    if value is not None and (len(value) > _MAX_EMAIL or not _EMAIL.fullmatch(value)):
        raise _bad("SUPPORT_EMAIL", "must be a plain email address")
    return value


def _base_url(environ: Mapping[str, str]) -> str | None:
    value = _optional(environ, "PUBLIC_BASE_URL")
    if value is None:
        return None
    scheme, host = _parts("PUBLIC_BASE_URL", value)
    if scheme == "https" or (scheme == "http" and host in _LOCAL_HOSTS):
        return value
    raise _bad("PUBLIC_BASE_URL", "must be https (or http on localhost / 127.0.0.1)")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_concurrent_jobs: int = DEFAULT_JOBS
    payment_required: bool = True
    stripe_payment_link_url: str | None = None
    stripe_payment_link_id: str | None = None
    public_base_url: str | None = None
    stripe_secret_key: Secret | None = field(default=None, repr=False)
    trusted_proxy_hops: int = 0  # entries from the right of X-Forwarded-For our proxy appended
    jobs_rate_limit: int | None = None  # POST /jobs per 10 min per client; None = off
    support_email: str | None = None  # shown on the pages when set

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> "Settings":
        data_dir = _optional(environ, "DATA_DIR")
        if data_dir is None:
            raise _bad("DATA_DIR", "is required")
        jobs = _jobs(environ)
        required = _payment_required(environ)
        link = _link(environ)
        base_url = _base_url(environ)
        hops = _proxy_hops(environ)
        key = _stripe_key(environ, required)  # Stripe variables last, so older errors keep priority
        if required and link is None:
            raise _bad("STRIPE_PAYMENT_LINK_URL", "is required when PAYMENT_REQUIRED is true")
        link_id = _link_id(environ, required)
        support = _support_email(environ)  # last, so older errors keep priority
        return cls(
            data_dir=Path(data_dir),
            max_concurrent_jobs=jobs,
            payment_required=required,
            stripe_payment_link_url=link,
            stripe_payment_link_id=link_id,
            public_base_url=base_url,
            stripe_secret_key=key,
            trusted_proxy_hops=hops,
            jobs_rate_limit=DEFAULT_JOBS_RATE_LIMIT,
            support_email=support,
        )
