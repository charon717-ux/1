from __future__ import annotations

import hashlib

import httpx
import pytest
from pydantic import ValidationError

from app.cli.public_policies import (
    DEFAULT_MANIFEST_PATH,
    PolicyCorpusError,
    PublicPolicyEntry,
    _download_official_pdf,
    load_manifest,
    validate_pdf_bytes,
)


def test_public_policy_manifest_uses_versioned_official_sources() -> None:
    manifest = load_manifest(DEFAULT_MANIFEST_PATH)

    assert manifest.corpus_version == "1.0.0"
    assert len(manifest.documents) == 4
    assert {entry.jurisdiction_id for entry in manifest.documents} == {"national"}
    assert {tag for entry in manifest.documents for tag in entry.permission_tags} == {"public"}


def test_pdf_validation_checks_magic_bytes_and_checksum() -> None:
    content = b"%PDF-1.7\npublic policy test"
    checksum = hashlib.sha256(content).hexdigest()

    validate_pdf_bytes(content, checksum)

    with pytest.raises(PolicyCorpusError, match="not a PDF"):
        validate_pdf_bytes(b"<html>not a pdf</html>", checksum)
    with pytest.raises(PolicyCorpusError, match="checksum mismatch"):
        validate_pdf_bytes(content, "0" * 64)


def test_public_policy_manifest_rejects_traversal_policy_id() -> None:
    with pytest.raises(ValidationError):
        PublicPolicyEntry(
            policy_id="../escape",
            title="Invalid policy",
            publisher="Test",
            document_number="test-1",
            published_on="2026-01-01",
            source_page_url="https://www.caac.gov.cn/test.html",
            download_url="https://www.caac.gov.cn/test.pdf",
            filename="test.pdf",
            raw_sha256="0" * 64,
            document_type="policy",
            jurisdiction_id="national",
            scenario_types=["general"],
            source_level="official",
            authority_level="official",
            permission_tags=["public"],
            version="1.0.0",
        )


def test_public_policy_redirect_is_validated_before_following(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.cli.public_policies.socket.getaddrinfo",
        lambda *args, **kwargs: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    visited_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        visited_hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/metadata"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(PolicyCorpusError, match="redirected outside"):
            _download_official_pdf(client, "https://www.caac.gov.cn/policy.pdf")

    assert visited_hosts == ["www.caac.gov.cn"]
