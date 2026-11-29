#!/usr/bin/env python3
"""Publish one already-approved Threads post that carries an image.

Loop 1 is the wrong door for this. It reads a Notion draft, may prepend a hook,
may append a CTA, and ThreadsService sends a container as media_type=TEXT when
no image_url is passed. This script does none of that. It reads one caption
file and one PNG, checks the caption length, and asks ThreadsService to create
an IMAGE container. Nothing is written to Notion.

The default caption and image on this branch are the owner-approved Anthropic
compute post (372 characters, no trailing newline) and the remade chart
assets/threads/anthropic-compute-salp.png. The NVDA tariff caption and candle
chart stay in the repo but are refused, so a dispatch that only sets dry_run
cannot republish them.

Another post can be selected with --text-file / --image-file / --expected-len
or the same values in THREADS_POST_TEXT_REL, THREADS_IMAGE_REL, and
THREADS_POST_EXPECTED_LEN. Those values are repo-relative paths under
assets/threads/. The caption text itself is never taken from the shell.

The image has to be on a public HTTPS URL. graph.threads.net downloads it
itself. The workflow sets IG_CARD_URL_BASE the same way instagram.yml does
(raw.githubusercontent.com + the repo + the ref) and this script appends the
selected PNG.

    python scripts/post_threads_image.py --dry-run
    THREADS_IMAGE_LIVE=yes python scripts/post_threads_image.py

The access token is read from the environment inside ThreadsService. This
script never prints it. A live run also GETs the image URL with no credential
attached and stops if that GET is not a public PNG or JPEG. After publish it
reads the media object back and refuses to report success unless the text
matches the caption exactly.
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings  # noqa: E402
from services.threads import ThreadsService, redact_secret  # noqa: E402
from utils.logging_setup import setup_logging  # noqa: E402

IMAGE_REL = "assets/threads/anthropic-compute-salp.png"
TEXT_REL = "assets/threads/anthropic-compute-salp.txt"
EXPECTED_LEN = 372
# SHA-256 of the caption file bytes (UTF-8, no trailing newline) and of the
# remade chart. The default post is refused if either file changes.
APPROVED_SHA256 = "d5eefaceb7e36ec620a5a1403b86267ea4b689e2f4b73c2202b8401c129dd07a"
APPROVED_IMAGE_SHA256 = "efd2f2956fae94d5d36dc0568ddf2f71e16f1fbf3691764881a05ee701076beb"
NVDA_IMAGE_NAME = "nvda-5d-yahoo-candle.png"
NVDA_TEXT_NAME = "nvda-tariff-post.txt"
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_MAX_BYTES = 8 * 1024 * 1024
_HKT = ZoneInfo("Asia/Hong_Kong")
_EMPTY = {"", "null", "none"}


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pick(cli: str, env_name: str, default: str) -> str:
    raw = (cli or os.getenv(env_name, "")).strip()
    if raw.lower() in _EMPTY:
        return default
    return raw


def _safe_rel(rel: str, suffix: str) -> str:
    """Repo-relative path under assets/threads/. No absolute paths, no .."""
    rel = rel.replace("\\", "/").strip()
    if rel.lower() in _EMPTY:
        raise RuntimeError("Post path is empty.")
    if rel.startswith("/") or "://" in rel:
        raise RuntimeError("Post path must be a repo-relative path under assets/threads/.")
    parts = Path(rel).parts
    if ".." in parts or not parts:
        raise RuntimeError("Post path must stay inside assets/threads/.")
    if not rel.endswith(suffix):
        raise RuntimeError(f"Post path must end with {suffix}.")
    if not rel.startswith("assets/threads/"):
        raise RuntimeError("Threads post files must live under assets/threads/.")
    path = (repo_root() / rel).resolve()
    if not path.is_relative_to(repo_root().resolve()):
        raise RuntimeError("Post path escapes the repository.")
    return rel


def selected_text_rel(cli: str = "") -> str:
    return _safe_rel(_pick(cli, "THREADS_POST_TEXT_REL", TEXT_REL), ".txt")


def selected_image_rel(cli: str = "") -> str:
    return _safe_rel(_pick(cli, "THREADS_IMAGE_REL", IMAGE_REL), ".png")


def selected_expected_len(cli: str = "") -> int:
    raw = _pick(cli, "THREADS_POST_EXPECTED_LEN", str(EXPECTED_LEN))
    if not raw.isdigit():
        raise RuntimeError(f"Expected length must be an integer, got {raw!r}.")
    return int(raw)


def load_post_text(path: Path | None = None, expected_len: int | None = None) -> str:
    """Return the caption. Refuse to continue if the length (or, for the
    default file, the bytes) changed."""
    path = path or (repo_root() / TEXT_REL)
    text = path.read_text(encoding="utf-8")
    expected = EXPECTED_LEN if expected_len is None else expected_len
    if len(text) != expected:
        raise RuntimeError(
            f"Post text length is {len(text)}, expected {expected}. "
            "Refusing to publish an altered post."
        )
    default_path = (repo_root() / TEXT_REL).resolve()
    if path.resolve() == default_path:
        digest = _sha256(text.encode("utf-8"))
        if expected != EXPECTED_LEN or digest != APPROVED_SHA256:
            raise RuntimeError(
                "Post text does not match the approved caption. "
                "Refusing to publish an altered post."
            )
    return text


def assert_not_nvda(text_rel: str, image_rel: str, text: str) -> None:
    """The 25 Nov NVDA post must not go out again from a dry_run toggle."""
    names = {Path(text_rel).name, Path(image_rel).name}
    if names & {NVDA_IMAGE_NAME, NVDA_TEXT_NAME} or "nvda-5d-yahoo" in image_rel or "nvda-tariff" in text_rel:
        raise RuntimeError("Refusing to publish the NVDA Threads assets.")
    nvda = repo_root() / "assets/threads" / NVDA_TEXT_NAME
    if nvda.is_file() and text == nvda.read_text(encoding="utf-8"):
        raise RuntimeError("Refusing to republish the NVDA caption.")


def assert_committed_image(path: Path, image_rel: str) -> None:
    data = path.read_bytes()
    if not data.startswith(_PNG):
        raise RuntimeError(f"{image_rel} is not a PNG.")
    if len(data) > _MAX_BYTES:
        raise RuntimeError("Image exceeds the Threads 8 MB limit.")
    if Path(image_rel).as_posix() == IMAGE_REL:
        digest = _sha256(data)
        if digest != APPROVED_IMAGE_SHA256:
            raise RuntimeError(
                "Image does not match the approved remade chart. Refusing to publish."
            )
        if data[12:16] != b"IHDR":
            raise RuntimeError("Approved chart is missing an IHDR chunk.")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        if (width, height) != (2400, 1350):
            raise RuntimeError(
                f"Approved chart dimensions are {width}x{height}, expected 2400x1350."
            )


def resolve_image_url(explicit: str, base: str, image_rel: str = IMAGE_REL) -> str:
    """Public URL Meta will fetch. `explicit` wins; otherwise base + image_rel."""
    explicit = (explicit or "").strip()
    if explicit:
        url = explicit
    else:
        base = (base or "").strip().rstrip("/")
        if not base:
            raise RuntimeError(
                "IG_CARD_URL_BASE is not set — no public image_url for graph.threads.net to fetch."
            )
        url = f"{base}/{image_rel}"
    lowered = url.lower()
    if not lowered.startswith("https://") or "access_token=" in lowered:
        raise RuntimeError("Threads image_url must be a public https URL.")
    return url


def assert_image_fetchable(url: str, logger: logging.Logger) -> None:
    """GET the image with no credential. Stop before create-container if Meta
    would not be able to download a PNG or JPEG from this URL."""
    import requests

    try:
        response = requests.get(url, timeout=30, allow_redirects=True)
    except Exception as exc:
        raise RuntimeError(f"Could not fetch image URL: {exc}") from exc
    body = response.content or b""
    ctype = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    logger.info(
        "public image check | status=%s | type=%s | bytes=%d",
        response.status_code, ctype or "unknown", len(body),
    )
    if not str(response.url).startswith("https://"):
        raise RuntimeError("Image URL redirected off https.")
    if response.status_code != 200:
        raise RuntimeError(f"Image URL returned HTTP {response.status_code}.")
    if not (body.startswith(_PNG) or body.startswith(_JPEG)):
        raise RuntimeError(
            f"Image URL did not return a PNG or JPEG (content-type={ctype or 'unknown'})."
        )
    if len(body) > _MAX_BYTES:
        raise RuntimeError("Image exceeds the Threads 8 MB limit.")
    if url.endswith(IMAGE_REL) and _sha256(body) != APPROVED_IMAGE_SHA256:
        raise RuntimeError(
            "Public image bytes do not match the approved remade chart. Refusing to publish."
        )


def _parse_timestamp(timestamp: str) -> datetime:
    raw = timestamp.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    if len(raw) >= 5 and raw[-5] in "+-" and raw[-3] != ":":
        raw = raw[:-2] + ":" + raw[-2:]
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def verify_published_text(
    media_id: str,
    expected: str,
    token: str,
    logger: logging.Logger,
    get=None,
    sleep=None,
) -> dict:
    """Read the published media and require the text to match `expected`.

    A mismatch raises immediately. A read that is not ready yet is retried.
    The token is never written to the logger. permalink is returned only when
    the API sends one.
    """
    import requests

    getter = get or requests.get
    sleeper = sleep or time.sleep
    last_error = "no response"
    for delay in (0.0, 2.0, 4.0):
        if delay:
            sleeper(delay)
        try:
            response = getter(
                f"https://graph.threads.net/v1.0/{media_id}",
                params={
                    "fields": "id,text,timestamp,media_type,permalink",
                    "access_token": token,
                },
                timeout=30,
            )
        except Exception as exc:
            last_error = redact_secret(str(exc), token)
            continue
        body = redact_secret(getattr(response, "text", "") or "", token)
        status = getattr(response, "status_code", 0)
        if status != 200:
            last_error = f"HTTP {status} {body[:300]}"
            continue
        try:
            data = response.json()
        except Exception as exc:
            last_error = redact_secret(str(exc), token)
            continue
        got = data.get("text")
        if not isinstance(got, str):
            last_error = "published post has no text field yet"
            continue
        if got != expected:
            raise RuntimeError(
                "Published text does not match the approved caption "
                f"(published_len={len(got)}, expected_len={len(expected)}, "
                f"published_sha256={_sha256(got.encode('utf-8'))}, "
                f"approved_sha256={_sha256(expected.encode('utf-8'))})."
            )
        permalink = data.get("permalink") or ""
        timestamp = data.get("timestamp") or ""
        published_at_hkt = ""
        if timestamp:
            try:
                published_at_hkt = _parse_timestamp(timestamp).astimezone(_HKT).strftime(
                    "%Y-%m-%d %H:%M:%S %Z"
                )
            except Exception:
                published_at_hkt = ""
        info = {
            "id": str(data.get("id") or media_id),
            "chars": len(got),
            "media_type": data.get("media_type") or "",
            "timestamp": timestamp,
            "published_at_hkt": published_at_hkt,
            "sha256": _sha256(got.encode("utf-8")),
        }
        if permalink:
            info["permalink"] = permalink
        logger.info(
            "verified published text | media_id=%s | chars=%d | sha256=%s | media_type=%s | timestamp=%s | published_at_hkt=%s",
            info["id"], info["chars"], info["sha256"], info["media_type"], timestamp, published_at_hkt or "unknown",
        )
        if permalink:
            logger.info("permalink=%s", permalink)
        return info
    raise RuntimeError(
        f"Could not verify published Threads post {media_id}: {redact_secret(last_error, token)}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Publish one approved Threads image post")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check the text and print the image URL. Do not call the Threads API.",
    )
    parser.add_argument("--text-file", default="", help="Repo-relative caption file under assets/threads/.")
    parser.add_argument("--image-file", default="", help="Repo-relative PNG under assets/threads/.")
    parser.add_argument("--expected-len", default="", help="Python len() the caption file must have.")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    dry_run = bool(args.dry_run)
    logger, log_path = setup_logging("threads-image", dry_run)
    token = settings.THREADS_ACCESS_TOKEN
    try:
        text_rel = selected_text_rel(args.text_file)
        image_rel = selected_image_rel(args.image_file)
        expected_len = selected_expected_len(args.expected_len)
        text = load_post_text(repo_root() / text_rel, expected_len)
        assert_not_nvda(text_rel, image_rel, text)
        url = resolve_image_url(os.getenv("THREADS_IMAGE_URL", ""), settings.IG_CARD_URL_BASE, image_rel)
        image_path = repo_root() / image_rel
        if not image_path.is_file():
            raise RuntimeError(f"Missing committed image {image_rel}")
        assert_committed_image(image_path, image_rel)
        logger.info(
            "dispatch context | ref=%s | sha=%s",
            os.getenv("GITHUB_REF", ""), os.getenv("GITHUB_SHA", ""),
        )
        logger.info(
            "approved Threads image post | chars=%d | file=%s | text=%s | log=%s",
            len(text), image_rel, text_rel, log_path.name,
        )
        logger.info("image_url=%s", url)
        logger.info("caption_sha256=%s", _sha256(text.encode("utf-8")))
        if not dry_run:
            if os.getenv("THREADS_IMAGE_LIVE", "").strip() != "yes":
                raise RuntimeError(
                    "Live publish requires THREADS_IMAGE_LIVE=yes. Refusing to call the Threads API."
                )
            if not token:
                raise RuntimeError("THREADS_ACCESS_TOKEN is not set.")
            if settings.THREADS_USER_ID:
                logger.info("THREADS_USER_ID is set; /me will not be called for the user id.")
            else:
                logger.info("THREADS_USER_ID is empty; the user id will be resolved from /me.")
            assert_image_fetchable(url, logger)
        media_id = ThreadsService(dry_run=dry_run, logger=logger).post_post(text, image_url=url)
        logger.info("threads media id=%s", media_id)
        if not dry_run:
            verify_published_text(media_id, text, token, logger)
        return 0
    except Exception as exc:
        logger.error("Threads image post failed: %s", redact_secret(str(exc), token))
        return 1


if __name__ == "__main__":
    sys.exit(main())
