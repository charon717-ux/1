from __future__ import annotations

import httpx
import pytest
from pydantic import ValidationError

from app.cli.policy_source_snapshots import (
    PolicySource,
    PolicySourceInventory,
    download_sources,
    sanitize_public_text,
    verify_snapshot_files,
)
from app.cli.public_policies import PolicyCorpusError


@pytest.fixture(autouse=True)
def mock_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.cli.policy_source_snapshots.socket.getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )


def test_policy_snapshot_inventory_rejects_non_government_hosts() -> None:
    with pytest.raises(ValidationError, match="government host"):
        PolicySource(
            source_id="invalid",
            title="无效来源",
            url="https://example.com/policy.html",
            jurisdiction_id="national",
            document_type="policy",
            published_on="2026-01-01",
        )


def test_policy_snapshot_downloads_html_and_records_hash(tmp_path) -> None:
    source = PolicySource(
        source_id="test-policy",
        title="测试公开政策",
        url="https://www.test.gov.cn/policy.html",
        jurisdiction_id="test",
        document_type="policy",
        published_on="2026-01-01",
    )
    inventory = PolicySourceInventory(
        corpus_id="test",
        corpus_version="1.0.0",
        retrieved_on="2026-07-20",
        sources=[source],
    )
    html = (
        "<!doctype html><html><body><h1>测试公开政策</h1><p>"
        + ("这是来自政府网站的公开政策正文。" * 20)
        + "</p><script>不可索引脚本</script></body></html>"
    ).encode()

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=html,
            headers={"content-type": "text/html; charset=utf-8"},
            request=httpx.Request("GET", "https://www.test.gov.cn/policy.html"),
        )

    lock = download_sources(
        inventory,
        raw_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    assert len(lock.sources) == 1
    assert lock.sources[0].sha256
    processed = (tmp_path / "processed" / "test-policy.txt").read_text(encoding="utf-8")
    assert "测试公开政策" in processed
    assert "不可索引脚本" not in processed


def test_policy_snapshot_rejects_redirect_to_non_government_host(tmp_path) -> None:
    source = PolicySource(
        source_id="redirected",
        title="重定向测试政策",
        url="https://www.test.gov.cn/policy.html",
        jurisdiction_id="test",
        document_type="policy",
        published_on="2026-01-01",
    )
    inventory = PolicySourceInventory(
        corpus_id="test",
        corpus_version="1.0.0",
        retrieved_on="2026-07-20",
        sources=[source],
    )

    visited_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visited_hosts.append(request.url.host)
        if request.url.host == "www.test.gov.cn":
            return httpx.Response(302, headers={"location": "https://evil.example/policy.html"})
        return httpx.Response(
            200,
            content=b"<html><body>" + (b"public policy text " * 20) + b"</body></html>",
            headers={"content-type": "text/html"},
        )

    with pytest.raises(PolicyCorpusError, match="redirected outside"):
        download_sources(
            inventory,
            raw_dir=tmp_path / "raw",
            processed_dir=tmp_path / "processed",
            client=httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
        )
    assert visited_hosts == ["www.test.gov.cn"]


def test_snapshot_verification_detects_raw_file_tampering(tmp_path) -> None:
    source = PolicySource(
        source_id="verified-policy",
        title="Verified public policy",
        url="https://www.test.gov.cn/policy.html",
        jurisdiction_id="test",
        document_type="policy",
        published_on="2026-01-01",
    )
    inventory = PolicySourceInventory(
        corpus_id="test",
        corpus_version="1.0.0",
        retrieved_on="2026-07-20",
        sources=[source],
    )
    html = b"<html><body>" + (b"verified public policy content " * 20) + b"</body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=html,
            headers={"content-type": "text/html; charset=utf-8"},
            request=request,
        )

    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    lock = download_sources(
        inventory,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    extracted = verify_snapshot_files(
        inventory,
        lock,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
    )
    assert "verified public policy" in extracted["verified-policy"]

    (raw_dir / lock.sources[0].filename).write_bytes(b"tampered")
    with pytest.raises(PolicyCorpusError, match="checksum mismatch"):
        verify_snapshot_files(
            inventory,
            lock,
            raw_dir=raw_dir,
            processed_dir=processed_dir,
        )


def test_public_text_sanitizer_masks_contact_values_before_indexing() -> None:
    sanitized = sanitize_public_text("Contact 13812345678 for public consultation")

    assert "13812345678" not in sanitized
    assert "138****5678" in sanitized


def test_policy_snapshot_rejects_traversal_identifiers_and_locked_filenames() -> None:
    with pytest.raises(ValidationError):
        PolicySource(
            source_id="../escape",
            title="Invalid source",
            url="https://www.test.gov.cn/policy.html",
            jurisdiction_id="test",
            document_type="policy",
            published_on="2026-01-01",
        )


def test_snapshot_verification_authenticates_processed_text(tmp_path) -> None:
    source = PolicySource(
        source_id="authenticated-policy",
        title="Authenticated public policy",
        url="https://www.test.gov.cn/policy.html",
        jurisdiction_id="test",
        document_type="policy",
        published_on="2026-01-01",
    )
    inventory = PolicySourceInventory(
        corpus_id="test",
        corpus_version="1.0.0",
        retrieved_on="2026-07-20",
        sources=[source],
    )
    html = b"<html><body>" + (b"authenticated public policy " * 20) + b"</body></html>"
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                content=html,
                headers={"content-type": "text/html"},
                request=request,
            )
        )
    )
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    lock = download_sources(
        inventory,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        client=client,
    )
    target = processed_dir / "authenticated-policy.txt"
    original = target.read_text(encoding="utf-8")
    target.write_text("x" * len(original), encoding="utf-8", newline="\n")

    with pytest.raises(PolicyCorpusError, match="Processed snapshot checksum mismatch"):
        verify_snapshot_files(
            inventory,
            lock,
            raw_dir=raw_dir,
            processed_dir=processed_dir,
        )
    client.close()
