from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import json
import socket
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import AnyHttpUrl, Field, model_validator
from sqlalchemy import select

from app.db.models import KnowledgeDocumentRecord
from app.db.session import get_database
from app.parsers.pdf import PdfDocumentParser
from app.repositories.knowledge import SqlAlchemyKnowledgeRepository
from app.schemas.domain import DataClassification, StrictModel
from app.schemas.retrieval import KnowledgeDocumentCreate
from app.services.knowledge import KnowledgeRetrievalService

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "public" / "policies" / "manifest.json"
DEFAULT_RAW_DIR = DEFAULT_MANIFEST_PATH.parent / "raw"
DEFAULT_PROCESSED_DIR = DEFAULT_MANIFEST_PATH.parent / "processed"
MAX_POLICY_BYTES = 20 * 1024 * 1024
OFFICIAL_HOSTS = frozenset(
    {
        "www.caac.gov.cn",
        "wap.miit.gov.cn",
        "www.miit.gov.cn",
        "xzfg.moj.gov.cn",
    }
)


class PolicyCorpusError(ValueError):
    """Raised when a public policy corpus cannot be verified or synchronized."""


class PublicPolicyEntry(StrictModel):
    policy_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    title: str = Field(min_length=1, max_length=200)
    publisher: str = Field(min_length=1, max_length=200)
    document_number: str = Field(min_length=1, max_length=128)
    published_on: date
    effective_from: date | None = None
    effective_to: date | None = None
    source_page_url: AnyHttpUrl
    download_url: AnyHttpUrl
    filename: str = Field(min_length=5, max_length=200)
    raw_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    document_type: str = Field(min_length=1, max_length=64)
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    department_id: str | None = Field(default=None, max_length=128)
    scenario_types: list[str] = Field(min_length=1, max_length=20)
    source_level: str = Field(min_length=1, max_length=64)
    authority_level: str = Field(min_length=1, max_length=64)
    permission_tags: list[str] = Field(min_length=1, max_length=20)
    version: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_source(self) -> PublicPolicyEntry:
        if Path(self.filename).name != self.filename or not self.filename.endswith(".pdf"):
            raise ValueError("filename must be a plain PDF filename")
        for source_url in (self.source_page_url, self.download_url):
            hostname = urlparse(str(source_url)).hostname
            if hostname not in OFFICIAL_HOSTS:
                raise ValueError("policy sources must use an approved official host")
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not be earlier than effective_from")
        return self


class PublicPolicyManifest(StrictModel):
    corpus_id: str = Field(min_length=1, max_length=128)
    corpus_version: str = Field(min_length=1, max_length=64)
    retrieved_on: date
    documents: list[PublicPolicyEntry] = Field(min_length=1, max_length=100)


def load_manifest(path: Path = DEFAULT_MANIFEST_PATH) -> PublicPolicyManifest:
    try:
        raw_manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PolicyCorpusError(f"Unable to read policy manifest: {path}") from exc
    return PublicPolicyManifest.model_validate(raw_manifest)


def validate_pdf_bytes(content: bytes, expected_sha256: str) -> None:
    if len(content) > MAX_POLICY_BYTES:
        raise PolicyCorpusError("Policy PDF exceeds the configured size limit")
    if not content.startswith(b"%PDF-"):
        raise PolicyCorpusError("Downloaded policy is not a PDF")
    actual_sha256 = hashlib.sha256(content).hexdigest()
    if actual_sha256 != expected_sha256:
        raise PolicyCorpusError(
            f"Policy checksum mismatch: expected {expected_sha256}, got {actual_sha256}"
        )


def verify_downloads(manifest: PublicPolicyManifest, raw_dir: Path) -> list[Path]:
    verified: list[Path] = []
    for entry in manifest.documents:
        path = _safe_child(raw_dir, entry.filename)
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise PolicyCorpusError(f"Policy PDF is missing: {path}") from exc
        validate_pdf_bytes(content, entry.raw_sha256)
        verified.append(path)
    return verified


def download_policies(manifest: PublicPolicyManifest, raw_dir: Path) -> list[Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []
    with httpx.Client(
        follow_redirects=False,
        timeout=60,
        headers={"User-Agent": "low-altitude-requirement-agent/0.1 public-policy-sync"},
    ) as client:
        for entry in manifest.documents:
            target = _safe_child(raw_dir, entry.filename)
            if target.exists():
                try:
                    validate_pdf_bytes(target.read_bytes(), entry.raw_sha256)
                    downloaded.append(target)
                    continue
                except PolicyCorpusError:
                    pass
            try:
                content = _download_official_pdf(client, str(entry.download_url))
            except httpx.HTTPError as exc:
                raise PolicyCorpusError(f"Failed to download policy: {entry.policy_id}") from exc
            validate_pdf_bytes(content, entry.raw_sha256)
            temporary_path = target.with_suffix(".pdf.part")
            temporary_path.write_bytes(content)
            temporary_path.replace(target)
            downloaded.append(target)
    return downloaded


def extract_policies(
    manifest: PublicPolicyManifest,
    raw_dir: Path,
    processed_dir: Path,
) -> dict[str, str]:
    verify_downloads(manifest, raw_dir)
    processed_dir.mkdir(parents=True, exist_ok=True)
    parser = PdfDocumentParser()
    extracted: dict[str, str] = {}
    for entry in manifest.documents:
        parsed = parser.parse(_safe_child(raw_dir, entry.filename).read_bytes())
        target = _safe_child(processed_dir, f"{entry.policy_id}.txt")
        target.write_text(parsed.text, encoding="utf-8", newline="\n")
        extracted[entry.policy_id] = parsed.text
    return extracted


def _validate_download_url(url: str) -> None:
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
        or hostname not in OFFICIAL_HOSTS
    ):
        raise PolicyCorpusError("Policy download redirected outside an approved official host")
    try:
        addresses = {
            item[4][0] for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        }
    except socket.gaierror as exc:
        raise PolicyCorpusError("Policy download host could not be resolved") from exc
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise PolicyCorpusError("Policy download host resolved to a non-public address")


def _download_official_pdf(
    client: httpx.Client,
    url: str,
    *,
    max_redirects: int = 5,
) -> bytes:
    current_url = url
    for redirect_count in range(max_redirects + 1):
        _validate_download_url(current_url)
        with client.stream("GET", current_url, follow_redirects=False) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location or redirect_count >= max_redirects:
                    raise PolicyCorpusError("Policy download exceeded the redirect limit")
                current_url = urljoin(current_url, location)
                continue
            response.raise_for_status()
            declared_size = response.headers.get("content-length")
            if declared_size is not None and int(declared_size) > MAX_POLICY_BYTES:
                raise PolicyCorpusError("Policy PDF exceeds the configured size limit")
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_POLICY_BYTES:
                    raise PolicyCorpusError("Policy PDF exceeds the configured size limit")
            return bytes(content)
    raise PolicyCorpusError("Policy download exceeded the redirect limit")


def _safe_child(root: Path, filename: str) -> Path:
    if Path(filename).name != filename:
        raise PolicyCorpusError("Policy filename must be a plain basename")
    resolved_root = root.resolve()
    target = (resolved_root / filename).resolve()
    if target.parent != resolved_root:
        raise PolicyCorpusError("Policy path escapes its configured directory")
    return target


async def index_policies(
    manifest: PublicPolicyManifest,
    extracted: dict[str, str],
) -> tuple[list[str], list[str]]:
    database = get_database()
    indexed: list[str] = []
    skipped: list[str] = []
    try:
        async with database.session_factory() as session:
            service = KnowledgeRetrievalService(repository=SqlAlchemyKnowledgeRepository(session))
            for entry in manifest.documents:
                content = extracted[entry.policy_id]
                content_checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
                existing = await session.scalar(
                    select(KnowledgeDocumentRecord).where(
                        KnowledgeDocumentRecord.checksum == content_checksum
                    )
                )
                if existing is not None:
                    metadata_matches = all(
                        (
                            existing.title == entry.title,
                            existing.document_type == entry.document_type,
                            existing.jurisdiction_id == entry.jurisdiction_id,
                            existing.department_id == entry.department_id,
                            existing.scenario_types == entry.scenario_types,
                            existing.effective_from == entry.effective_from,
                            existing.effective_to == entry.effective_to,
                            existing.source_url == str(entry.source_page_url),
                            existing.source_level == entry.source_level,
                            existing.authority_level == entry.authority_level,
                            existing.data_classification == DataClassification.PUBLIC.value,
                            existing.permission_tags == entry.permission_tags,
                            existing.version == entry.version,
                        )
                    )
                    if not metadata_matches:
                        raise PolicyCorpusError(
                            f"Policy content exists with different metadata: {entry.policy_id}"
                        )
                    skipped.append(entry.policy_id)
                    continue
                conflicting_id = await session.scalar(
                    select(KnowledgeDocumentRecord.id).where(
                        KnowledgeDocumentRecord.title == entry.title,
                        KnowledgeDocumentRecord.version == entry.version,
                    )
                )
                if conflicting_id is not None:
                    raise PolicyCorpusError(
                        f"Policy version already exists with different content: {entry.policy_id}"
                    )
                await service.ingest(
                    KnowledgeDocumentCreate(
                        title=entry.title,
                        content=content,
                        document_type=entry.document_type,
                        jurisdiction_id=entry.jurisdiction_id,
                        department_id=entry.department_id,
                        scenario_types=entry.scenario_types,
                        effective_from=entry.effective_from,
                        effective_to=entry.effective_to,
                        source_url=entry.source_page_url,
                        source_level=entry.source_level,
                        authority_level=entry.authority_level,
                        data_classification=DataClassification.PUBLIC,
                        permission_tags=entry.permission_tags,
                        version=entry.version,
                    )
                )
                indexed.append(entry.policy_id)
            await session.commit()
    finally:
        await database.dispose()
        get_database.cache_clear()
    return indexed, skipped


def _build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Synchronize official public policy documents")
    parser.add_argument("command", choices=("download", "verify", "extract", "index", "sync"))
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    return parser


def main() -> int:
    args = _build_argument_parser().parse_args()
    manifest = load_manifest(args.manifest)
    try:
        if args.command in {"download", "sync"}:
            paths = download_policies(manifest, args.raw_dir)
            print(f"downloaded_or_verified={len(paths)}")
        if args.command == "verify":
            paths = verify_downloads(manifest, args.raw_dir)
            print(f"verified={len(paths)}")
        if args.command in {"extract", "index", "sync"}:
            extracted = extract_policies(manifest, args.raw_dir, args.processed_dir)
            print(f"extracted={len(extracted)}")
        if args.command in {"index", "sync"}:
            indexed, skipped = asyncio.run(index_policies(manifest, extracted))
            print(f"indexed={len(indexed)} skipped={len(skipped)}")
    except PolicyCorpusError as exc:
        print(f"policy_sync_error={exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
