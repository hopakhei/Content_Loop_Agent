"""The one-off Threads image post: exact caption, public image URL, no Notion."""
import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import post_threads_image as post  # noqa: E402
from config import settings  # noqa: E402

# The approved caption. Python len is 372 with the blank lines and no trailing
# newline. The committed file must match this exactly. SHA-256 is of the file
# bytes, which are the UTF-8 encoding of this string.
APPROVED = (
    "Leopold Aschenbrenner 的 Situational Awareness LP 最新投資者信估計：2026 年第三季，Anthropic 每月算力與基礎設施開支達 32.9 億美元，其中約 4.2 億美元用於公司內部使用 Claude，佔總算力 13%，較上半年每月約 4,410 萬美元大幅上升。\n"
    "\n"
    "SALP 估計，這筆內部用量幾乎相當於服務全部外部收入所需算力的一半；亦即全球 Claude 使用量約有三分之一，來自這一家公司自己。\n"
    "\n"
    "可以確定的是，員工正在動用大量集群做運算。\n"
    "\n"
    "若這不只是單一公司的特殊情況，真正的問題可能不是需求已經見頂，而是人類的組織仍遠遠未適應這種新的工作方式。\n"
    "\n"
    "短期內，說「人工智能需求已經到頂」的人或許是對的，因為企業仍未反應過來；但未來五到十年，情況會變得很清楚。未來一定與現在很不一樣。"
)


def test_approved_caption_file_is_unchanged():
    raw = (ROOT / post.TEXT_REL).read_bytes()
    text = raw.decode("utf-8")
    assert text == APPROVED
    assert len(text) == 372
    assert not text.endswith("\n")
    assert hashlib.sha256(raw).hexdigest() == post.APPROVED_SHA256
    assert post.load_post_text() == APPROVED


def test_image_file_is_the_remade_chart():
    data = (ROOT / post.IMAGE_REL).read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(data) <= 8 * 1024 * 1024
    assert hashlib.sha256(data).hexdigest() == post.APPROVED_IMAGE_SHA256
    # IHDR width and height. 2400x1350 is within the Threads image limits
    # (PNG, under 8 MB, aspect ratio 16:9, under the 10:1 cap).
    assert data[12:16] == b"IHDR"
    assert int.from_bytes(data[16:20], "big") == 2400
    assert int.from_bytes(data[20:24], "big") == 1350


def test_defaults_are_not_the_nvda_post():
    assert post.TEXT_REL == "assets/threads/anthropic-compute-salp.txt"
    assert post.IMAGE_REL == "assets/threads/anthropic-compute-salp.png"
    assert post.EXPECTED_LEN == 372
    assert "nvda" not in post.TEXT_REL
    assert "nvda" not in post.IMAGE_REL
    # The earlier post's files stay in the tree, but they are not the default.
    assert (ROOT / "assets/threads/nvda-tariff-post.txt").is_file()
    assert (ROOT / "assets/threads/nvda-5d-yahoo-candle.png").is_file()


def test_image_url_uses_the_public_card_base():
    url = post.resolve_image_url("", "https://raw.githubusercontent.com/o/r/br/")
    assert url == (
        "https://raw.githubusercontent.com/o/r/br/assets/threads/anthropic-compute-salp.png"
    )
    custom = post.resolve_image_url(
        "", "https://raw.githubusercontent.com/o/r/br/", "assets/threads/other.png"
    )
    assert custom.endswith("/assets/threads/other.png")


def test_explicit_image_url_and_rejects_token_or_http():
    assert post.resolve_image_url("https://cdn.example/a.png", "") == "https://cdn.example/a.png"
    with pytest.raises(RuntimeError):
        post.resolve_image_url("", "")
    with pytest.raises(RuntimeError):
        post.resolve_image_url("http://cdn.example/a.png", "")
    with pytest.raises(RuntimeError):
        post.resolve_image_url("https://cdn.example/a.png?access_token=abc", "")


def test_altered_caption_is_refused(tmp_path):
    path = tmp_path / "post.txt"
    path.write_text(APPROVED + "。", encoding="utf-8")
    with pytest.raises(RuntimeError, match="altered"):
        post.load_post_text(path)


def test_custom_caption_must_match_its_expected_length(tmp_path):
    path = tmp_path / "other.txt"
    path.write_text("甲乙丙", encoding="utf-8")
    assert post.load_post_text(path, expected_len=3) == "甲乙丙"
    with pytest.raises(RuntimeError, match="altered"):
        post.load_post_text(path, expected_len=4)


def test_path_selection_stays_inside_assets_threads(monkeypatch):
    monkeypatch.delenv("THREADS_POST_TEXT_REL", raising=False)
    monkeypatch.delenv("THREADS_IMAGE_REL", raising=False)
    monkeypatch.delenv("THREADS_POST_EXPECTED_LEN", raising=False)
    assert post.selected_text_rel("") == post.TEXT_REL
    assert post.selected_image_rel("") == post.IMAGE_REL
    assert post.selected_expected_len("") == 372
    monkeypatch.setenv("THREADS_POST_TEXT_REL", "null")
    monkeypatch.setenv("THREADS_IMAGE_REL", "")
    assert post.selected_text_rel("") == post.TEXT_REL
    assert post.selected_image_rel("") == post.IMAGE_REL
    with pytest.raises(RuntimeError):
        post.selected_text_rel("../nvda-tariff-post.txt")
    with pytest.raises(RuntimeError):
        post.selected_image_rel("/tmp/anthropic-compute-salp.png")
    with pytest.raises(RuntimeError):
        post.selected_text_rel("assets/threads/caption.md")
    with pytest.raises(RuntimeError, match="integer"):
        post.selected_expected_len("372 chars")


def test_nvda_assets_are_refused():
    nvda = (ROOT / "assets/threads/nvda-tariff-post.txt").read_text(encoding="utf-8")
    with pytest.raises(RuntimeError, match="NVDA"):
        post.assert_not_nvda(
            "assets/threads/nvda-tariff-post.txt",
            post.IMAGE_REL,
            nvda,
        )
    with pytest.raises(RuntimeError, match="NVDA"):
        post.assert_not_nvda(post.TEXT_REL, "assets/threads/nvda-5d-yahoo-candle.png", APPROVED)
    with pytest.raises(RuntimeError, match="NVDA"):
        post.assert_not_nvda(post.TEXT_REL, post.IMAGE_REL, nvda)


def _patch_settings(monkeypatch, token=""):
    monkeypatch.setattr(settings, "THREADS_ACCESS_TOKEN", token)
    monkeypatch.setattr(settings, "THREADS_USER_ID", "")
    monkeypatch.setattr(settings, "IG_CARD_URL_BASE", "https://raw.githubusercontent.com/o/r/br/")
    monkeypatch.delenv("THREADS_IMAGE_URL", raising=False)
    monkeypatch.delenv("THREADS_POST_TEXT_REL", raising=False)
    monkeypatch.delenv("THREADS_IMAGE_REL", raising=False)
    monkeypatch.delenv("THREADS_POST_EXPECTED_LEN", raising=False)
    monkeypatch.setenv("THREADS_IMAGE_LIVE", "yes")


def test_dry_run_uses_exact_text_and_does_not_need_a_token(monkeypatch):
    _patch_settings(monkeypatch, token="")
    seen = {}

    class Spy:
        def __init__(self, dry_run=False, logger=None):
            seen["dry_run"] = dry_run

        def post_post(self, text, reply_to=None, *, image_url=None):
            seen["text"] = text
            seen["reply_to"] = reply_to
            seen["image_url"] = image_url
            return "DRYRUN-TH-test"

    def verify_should_not_run(*args, **kwargs):
        raise AssertionError("live verify ran during dry-run")

    monkeypatch.setattr(post, "ThreadsService", Spy)
    monkeypatch.setattr(post, "verify_published_text", verify_should_not_run)
    assert post.main(["--dry-run"]) == 0
    assert seen == {
        "dry_run": True,
        "text": APPROVED,
        "reply_to": None,
        "image_url": "https://raw.githubusercontent.com/o/r/br/" + post.IMAGE_REL,
    }
    assert "nvda" not in seen["image_url"]
    assert len(seen["text"]) == 372


def test_dry_run_refuses_nvda_selection(monkeypatch):
    _patch_settings(monkeypatch, token="")

    class Spy:
        def __init__(self, *args, **kwargs):
            raise AssertionError("service constructed for NVDA assets")

        def post_post(self, *args, **kwargs):
            raise AssertionError("published")

    monkeypatch.setattr(post, "ThreadsService", Spy)
    assert post.main(["--dry-run", "--image-file", "assets/threads/nvda-5d-yahoo-candle.png"]) == 1


def test_live_run_refuses_without_the_live_flag(monkeypatch):
    _patch_settings(monkeypatch, token="super-secret-token-value")
    monkeypatch.setenv("THREADS_IMAGE_LIVE", "no")

    class Spy:
        def __init__(self, *args, **kwargs):
            raise AssertionError("service constructed without THREADS_IMAGE_LIVE=yes")

        def post_post(self, *args, **kwargs):
            raise AssertionError("published")

    monkeypatch.setattr(post, "ThreadsService", Spy)
    assert post.main([]) == 1


def test_live_run_checks_the_image_before_publishing(monkeypatch, capsys):
    token = "super-secret-token-value"
    _patch_settings(monkeypatch, token=token)
    seen = {}

    def fake_fetch(url, logger):
        seen["fetched"] = url

    class Spy:
        def __init__(self, dry_run=False, logger=None):
            seen["dry_run"] = dry_run

        def post_post(self, text, reply_to=None, *, image_url=None):
            seen["text"] = text
            seen["image_url"] = image_url
            return "181818"

    def fake_verify(media_id, expected, got_token, logger):
        seen["verified_id"] = media_id
        seen["verified_text"] = expected
        seen["token_passed"] = got_token
        logger.info("verified published text | media_id=%s | chars=%d", media_id, len(expected))
        return {"id": media_id, "published_at_hkt": "2026-11-29 09:39:00 HKT"}

    monkeypatch.setattr(post, "assert_image_fetchable", fake_fetch)
    monkeypatch.setattr(post, "ThreadsService", Spy)
    monkeypatch.setattr(post, "verify_published_text", fake_verify)
    assert post.main([]) == 0
    assert seen["dry_run"] is False
    assert seen["text"] == APPROVED
    assert len(seen["text"]) == 372
    assert seen["fetched"] == seen["image_url"]
    assert seen["verified_id"] == "181818"
    assert seen["verified_text"] == APPROVED
    assert seen["token_passed"] == token
    captured = capsys.readouterr()
    assert token not in captured.out
    assert token not in captured.err
    for path in (ROOT / "logs").glob("threads-image_*.log"):
        assert token not in path.read_text(encoding="utf-8")


def test_live_run_does_not_publish_when_the_image_is_not_public(monkeypatch, capsys):
    token = "super-secret-token-value"
    _patch_settings(monkeypatch, token=token)

    def boom(url, logger):
        raise RuntimeError(f"Meta said no for access_token={token}")

    class Spy:
        def __init__(self, dry_run=False, logger=None):
            raise AssertionError("service constructed before the image check failed")

        def post_post(self, *args, **kwargs):
            raise AssertionError("published")

    monkeypatch.setattr(post, "assert_image_fetchable", boom)
    monkeypatch.setattr(post, "ThreadsService", Spy)
    assert post.main([]) == 1
    captured = capsys.readouterr()
    assert token not in captured.out
    assert token not in captured.err
    assert "***" in captured.out
    for path in (ROOT / "logs").glob("threads-image_*.log"):
        assert token not in path.read_text(encoding="utf-8")


def test_verify_published_text_requires_an_exact_match():
    expected = APPROVED

    class Ok:
        status_code = 200
        text = ""

        def json(self):
            return {
                "id": "17990000000000001",
                "text": expected,
                "timestamp": "2026-11-29T01:39:00+0000",
                "media_type": "IMAGE",
                "permalink": "https://www.threads.net/@90s.pm.investing/post/AbCdEf",
            }

    class Bad:
        status_code = 200
        text = ""

        def json(self):
            return {"id": "1", "text": expected + "。", "media_type": "IMAGE"}

    logger = type("L", (), {"info": staticmethod(lambda *a, **k: None)})()
    info = post.verify_published_text("17990000000000001", expected, "super-secret-token-value", logger, get=lambda *a, **k: Ok())
    assert info["chars"] == 372
    assert info["sha256"] == post.APPROVED_SHA256
    assert info["published_at_hkt"] == "2026-11-29 09:39:00 HKT"
    assert info["permalink"] == "https://www.threads.net/@90s.pm.investing/post/AbCdEf"
    with pytest.raises(RuntimeError, match="does not match"):
        post.verify_published_text("1", expected, "super-secret-token-value", logger, get=lambda *a, **k: Bad())


def test_verify_redacts_the_token_when_the_read_fails():
    token = "super-secret-token-value"

    def boom(*args, **kwargs):
        raise RuntimeError(f"failed url with access_token={token}")

    logger = type("L", (), {"info": staticmethod(lambda *a, **k: None)})()
    with pytest.raises(RuntimeError) as err:
        post.verify_published_text("1", APPROVED, token, logger, get=boom, sleep=lambda _seconds: None)
    assert token not in str(err.value)
    assert "***" in str(err.value)


def test_public_default_image_must_match_the_remade_chart():
    class Response:
        def __init__(self, body, status=200):
            self.content = body
            self.status_code = status
            self.url = "https://raw.githubusercontent.com/o/r/br/" + post.IMAGE_REL
            self.headers = {"Content-Type": "image/png"}

    approved = (ROOT / post.IMAGE_REL).read_bytes()
    logger = type("L", (), {"info": staticmethod(lambda *a, **k: None)})()

    def fake_get(url, timeout=30, allow_redirects=True):
        assert "access_token=" not in url
        return Response(approved)

    import requests

    original = requests.get
    requests.get = fake_get
    try:
        post.assert_image_fetchable(
            "https://raw.githubusercontent.com/o/r/br/" + post.IMAGE_REL, logger
        )
        requests.get = lambda *a, **k: Response(b"\x89PNG\r\n\x1a\n" + b"not-the-chart")
        with pytest.raises(RuntimeError, match="remade chart"):
            post.assert_image_fetchable(
                "https://raw.githubusercontent.com/o/r/br/" + post.IMAGE_REL, logger
            )
    finally:
        requests.get = original


def test_workflow_is_a_manual_dispatch_and_does_not_touch_notion_or_loop1():
    workflow = (ROOT / ".github/workflows/post-threads-image.yml").read_text(encoding="utf-8")
    post_loop = (ROOT / ".github/workflows/post.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "schedule:" not in workflow
    assert "NOTION" not in workflow
    assert "secrets.THREADS_ACCESS_TOKEN" in workflow
    assert "secrets.THREADS_USER_ID" in workflow
    assert "raw.githubusercontent.com" in workflow
    assert "required: true" not in workflow
    assert 'default: "assets/threads/anthropic-compute-salp.txt"' in workflow
    assert 'default: "assets/threads/anthropic-compute-salp.png"' in workflow
    assert 'default: "372"' in workflow
    assert "nvda-5d-yahoo-candle.png" not in workflow
    assert "nvda-tariff-post.txt" not in workflow
    assert "python scripts/post_threads_image.py $EXTRA" in workflow
    assert "github.event.inputs.dry_run" in workflow
    assert "THREADS_IMAGE_LIVE" in workflow
    assert "\n  push:" not in workflow
    assert "anthropic-compute-salp.once" not in workflow
    # Loop 1's cron and Notion pickup stay on the original workflow.
    assert 'cron: "30 4 * * *"' in post_loop
    assert "NOTION_CONTENT_DRAFTS_DB" in post_loop
    assert "post-threads-image" not in post_loop
