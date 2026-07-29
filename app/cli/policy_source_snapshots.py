from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import re
import socket
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import AnyHttpUrl, Field, model_validator
from sqlalchemy import select

from app.cli.public_policies import PolicyCorpusError
from app.config import get_settings
from app.db.models import KnowledgeDocumentRecord
from app.db.session import get_database
from app.parsers.pdf import PdfDocumentParser
from app.provider_factory import build_embedding_provider
from app.repositories.knowledge import SqlAlchemyKnowledgeRepository
from app.schemas.domain import DataClassification, StrictModel
from app.schemas.retrieval import KnowledgeDocumentCreate
from app.security.content import SensitiveDataDetector
from app.services.knowledge import KnowledgeRetrievalService

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INVENTORY = PROJECT_ROOT / "data" / "public" / "policies" / "phase8_sources.json"
DEFAULT_RAW_DIR = DEFAULT_INVENTORY.parent / "raw" / "phase8"
DEFAULT_PROCESSED_DIR = DEFAULT_INVENTORY.parent / "processed" / "phase8"
DEFAULT_LOCK = DEFAULT_INVENTORY.parent / "phase8_sources.lock.json"
MAX_SOURCE_BYTES = 20 * 1024 * 1024


class PolicySource(StrictModel):
    source_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    title: str = Field(min_length=1, max_length=200)
    url: AnyHttpUrl
    jurisdiction_id: str = Field(min_length=1, max_length=128)
    document_type: str = Field(min_length=1, max_length=64)
    published_on: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def validate_official_source(self) -> PolicySource:
        parsed = urlparse(str(self.url))
        hostname = parsed.hostname or ""
        if parsed.scheme != "https" or not (hostname == "gov.cn" or hostname.endswith(".gov.cn")):
            raise ValueError("phase-eight policy sources must use an HTTPS government host")
        return self


class PolicySourceInventory(StrictModel):
    corpus_id: str = Field(min_length=1, max_length=128)
    corpus_version: str = Field(min_length=1, max_length=64)
    retrieved_on: date
    sources: list[PolicySource] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_unique_sources(self) -> PolicySourceInventory:
        source_ids = [source.source_id for source in self.sources]
        source_urls = [str(source.url) for source in self.sources]
        if len(source_ids) != len(set(source_ids)) or len(source_urls) != len(set(source_urls)):
            raise ValueError("policy source ids and urls must be unique")
        return self


class LockedPolicySource(StrictModel):
    source_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    source_url: AnyHttpUrl
    final_url: AnyHttpUrl
    filename: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*\.(?:pdf|html)$")
    content_type: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    extracted_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    byte_count: int = Field(gt=0)
    extracted_char_count: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_filename_matches_source(self) -> LockedPolicySource:
        if self.filename not in {f"{self.source_id}.pdf", f"{self.source_id}.html"}:
            raise ValueError("locked filename must be derived from source_id")
        return self


class PolicySourceLock(StrictModel):
    corpus_id: str
    corpus_version: str
    retrieved_on: date
    sources: list[LockedPolicySource]


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._hidden_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.casefold() in {"script", "style", "noscript", "svg"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "noscript", "svg"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._hidden_depth == 0 and data.strip():
            self.parts.append(data.strip())


def load_inventory(path: Path = DEFAULT_INVENTORY) -> PolicySourceInventory:
    return PolicySourceInventory.model_validate_json(path.read_bytes())


def load_lock(path: Path = DEFAULT_LOCK) -> PolicySourceLock:
    return PolicySourceLock.model_validate_json(path.read_bytes())


def download_sources(
    inventory: PolicySourceInventory,
    *,
    raw_dir: Path,
    processed_dir: Path,
    client: httpx.Client | None = None,
) -> PolicySourceLock:
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    owned_client = client is None
    active_client = client or httpx.Client(
        follow_redirects=False,
        timeout=60,
        headers={"User-Agent": "low-altitude-requirement-agent/0.2 public-source-sync"},
    )
    locked: list[LockedPolicySource] = []
    try:
        for source in inventory.sources:
            try:
                final_url, response_headers, content = _download_bounded(
                    active_client,
                    str(source.url),
                    max_bytes=MAX_SOURCE_BYTES,
                )
            except httpx.HTTPError as exc:
                status_code = (
                    exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                )
                detail = type(exc).__name__
                if status_code is not None:
                    detail = f"{detail}:{status_code}"
                raise PolicyCorpusError(
                    f"Failed to download source: {source.source_id} ({detail})"
                ) from exc
            if not content:
                raise PolicyCorpusError(f"Invalid source size: {source.source_id}")
            extension, text = _extract_text(content, response_headers.get("content-type", ""))
            if len(text) < 100:
                raise PolicyCorpusError(f"Extracted source is too short: {source.source_id}")
            filename = f"{source.source_id}{extension}"
            _safe_child(raw_dir, filename).write_bytes(content)
            _safe_child(processed_dir, f"{source.source_id}.txt").write_text(
                text, encoding="utf-8", newline="\n"
            )
            locked.append(
                LockedPolicySource(
                    source_id=source.source_id,
                    source_url=source.url,
                    final_url=final_url,
                    filename=filename,
                    content_type="application/pdf" if extension == ".pdf" else "text/html",
                    sha256=hashlib.sha256(content).hexdigest(),
                    extracted_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    byte_count=len(content),
                    extracted_char_count=len(text),
                )
            )
    finally:
        if owned_client:
            active_client.close()
    return PolicySourceLock(
        corpus_id=inventory.corpus_id,
        corpus_version=inventory.corpus_version,
        retrieved_on=inventory.retrieved_on,
        sources=locked,
    )


def verify_snapshot_files(
    inventory: PolicySourceInventory,
    lock: PolicySourceLock,
    *,
    raw_dir: Path,
    processed_dir: Path,
) -> dict[str, str]:
    if (lock.corpus_id, lock.corpus_version) != (
        inventory.corpus_id,
        inventory.corpus_version,
    ):
        raise PolicyCorpusError("Snapshot lock does not match the source inventory")
    source_ids = [source.source_id for source in inventory.sources]
    locked_ids = [source.source_id for source in lock.sources]
    if locked_ids != source_ids or len(set(locked_ids)) != len(locked_ids):
        raise PolicyCorpusError("Snapshot lock source order does not match the inventory")

    extracted: dict[str, str] = {}
    for locked in lock.sources:
        raw_path = _safe_child(raw_dir, locked.filename)
        processed_path = _safe_child(processed_dir, f"{locked.source_id}.txt")
        try:
            raw_content = raw_path.read_bytes()
            with processed_path.open("r", encoding="utf-8", newline="") as stream:
                text = stream.read()
        except OSError as exc:
            raise PolicyCorpusError(f"Snapshot file is missing: {locked.source_id}") from exc
        if hashlib.sha256(raw_content).hexdigest() != locked.sha256:
            raise PolicyCorpusError(f"Snapshot checksum mismatch: {locked.source_id}")
        if len(raw_content) != locked.byte_count or len(text) != locked.extracted_char_count:
            raise PolicyCorpusError(f"Snapshot size mismatch: {locked.source_id}")
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != locked.extracted_sha256:
            raise PolicyCorpusError(f"Processed snapshot checksum mismatch: {locked.source_id}")
        extracted[locked.source_id] = text
    return extracted


def sanitize_public_text(text: str) -> str:
    """Mask contact-like values before indexing while preserving the raw snapshot."""
    sanitized = text
    for finding in reversed(SensitiveDataDetector().scan(text)):
        sanitized = sanitized[: finding.start] + finding.masked_value + sanitized[finding.end :]
    return sanitized


async def index_snapshot_sources(
    inventory: PolicySourceInventory,
    extracted: dict[str, str],
) -> tuple[list[str], list[str]]:
    database = get_database()
    settings = get_settings()
    indexed: list[str] = []
    skipped: list[str] = []
    try:
        async with database.session_factory() as session:
            service = KnowledgeRetrievalService(
                repository=SqlAlchemyKnowledgeRepository(session),
                embedding_provider=build_embedding_provider(settings),
            )
            for source in inventory.sources:
                content = sanitize_public_text(extracted[source.source_id])
                checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
                version = f"{inventory.corpus_version}-{source.published_on.isoformat()}"
                authority_level = (
                    "consultation_draft"
                    if "consultation" in source.document_type
                    else "official_reference"
                )
                existing = await session.scalar(
                    select(KnowledgeDocumentRecord).where(
                        KnowledgeDocumentRecord.checksum == checksum
                    )
                )
                if existing is not None:
                    metadata_matches = all(
                        (
                            existing.title == source.title,
                            existing.document_type == source.document_type,
                            existing.jurisdiction_id == source.jurisdiction_id,
                            existing.department_id is None,
                            existing.scenario_types == ["general"],
                            existing.effective_from == source.published_on,
                            existing.effective_to == source.effective_to,
                            existing.source_url == str(source.url),
                            existing.source_level == "official_public_source",
                            existing.authority_level == authority_level,
                            existing.data_classification == DataClassification.PUBLIC.value,
                            existing.permission_tags == ["public"],
                            existing.version == version,
                        )
                    )
                    if not metadata_matches:
                        raise PolicyCorpusError(
                            "Policy snapshot content exists with different metadata: "
                            f"{source.source_id}"
                        )
                    skipped.append(source.source_id)
                    continue
                conflicting_id = await session.scalar(
                    select(KnowledgeDocumentRecord.id).where(
                        KnowledgeDocumentRecord.title == source.title,
                        KnowledgeDocumentRecord.version == version,
                    )
                )
                if conflicting_id is not None:
                    raise PolicyCorpusError(
                        "Policy snapshot version conflicts with existing content: "
                        f"{source.source_id}"
                    )
                await service.ingest(
                    KnowledgeDocumentCreate(
                        title=source.title,
                        content=content,
                        document_type=source.document_type,
                        jurisdiction_id=source.jurisdiction_id,
                        department_id=None,
                        scenario_types=["general"],
                        effective_from=source.published_on,
                        effective_to=source.effective_to,
                        source_url=source.url,
                        source_level="official_public_source",
                        authority_level=authority_level,
                        data_classification=DataClassification.PUBLIC,
                        permission_tags=["public"],
                        version=version,
                    )
                )
                indexed.append(source.source_id)
            await session.commit()
    finally:
        await database.dispose()
        get_database.cache_clear()
        get_settings.cache_clear()
    return indexed, skipped


def _validate_request_url(url: str) -> None:
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
        or not (hostname == "gov.cn" or hostname.endswith(".gov.cn"))
    ):
        raise PolicyCorpusError("Official source redirected outside an approved government host")
    try:
        addresses = {
            item[4][0] for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        }
    except socket.gaierror as exc:
        raise PolicyCorpusError("Official source host could not be resolved") from exc
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise PolicyCorpusError("Official source resolved to a non-public address")


def _download_bounded(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
    max_redirects: int = 5,
) -> tuple[str, httpx.Headers, bytes]:
    current_url = url
    for redirect_count in range(max_redirects + 1):
        _validate_request_url(current_url)
        with client.stream("GET", current_url, follow_redirects=False) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location or redirect_count >= max_redirects:
                    raise PolicyCorpusError("Official source exceeded the redirect limit")
                current_url = urljoin(current_url, location)
                continue
            response.raise_for_status()
            declared_size = response.headers.get("content-length")
            if declared_size is not None and int(declared_size) > max_bytes:
                raise PolicyCorpusError("Official source exceeds the configured size limit")
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise PolicyCorpusError("Official source exceeds the configured size limit")
            return str(response.url), response.headers, bytes(content)
    raise PolicyCorpusError("Official source exceeded the redirect limit")


def _safe_child(root: Path, filename: str) -> Path:
    if Path(filename).name != filename:
        raise PolicyCorpusError("Snapshot filename must be a plain basename")
    resolved_root = root.resolve()
    target = (resolved_root / filename).resolve()
    if target.parent != resolved_root:
        raise PolicyCorpusError("Snapshot path escapes its configured directory")
    return target


def _extract_text(content: bytes, content_type: str) -> tuple[str, str]:
    if content.startswith(b"%PDF-"):
        return ".pdf", PdfDocumentParser().parse(content).text
    sample = content[:1_024].lower()
    if (
        "html" not in content_type.casefold()
        and b"<html" not in sample
        and b"<!doctype" not in sample
    ):
        raise PolicyCorpusError("Official source is neither a PDF nor an HTML page")
    encoding_match = re.search(rb"charset=[\"']?([a-zA-Z0-9_-]+)", content[:4_096], re.I)
    encoding = encoding_match.group(1).decode("ascii") if encoding_match else "utf-8"
    try:
        html = content.decode(encoding, errors="replace")
    except LookupError:
        html = content.decode("utf-8", errors="replace")
    parser = _VisibleTextParser()
    parser.feed(html)
    return ".html", "\n".join(parser.parts)


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronize official phase-eight policy sources")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("snapshot", "verify", "index", "sync"),
        default="snapshot",
    )
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    args = parser.parse_args()
    try:
        inventory = load_inventory(args.inventory)
        if args.command in {"snapshot", "sync"}:
            lock = download_sources(
                inventory,
                raw_dir=args.raw_dir,
                processed_dir=args.processed_dir,
            )
            args.lock.write_text(lock.model_dump_json(indent=2), encoding="utf-8", newline="\n")
            print(f"snapshotted={len(lock.sources)}")
        else:
            lock = load_lock(args.lock)
        if args.command in {"verify", "index", "sync"}:
            extracted = verify_snapshot_files(
                inventory,
                lock,
                raw_dir=args.raw_dir,
                processed_dir=args.processed_dir,
            )
            print(f"verified={len(extracted)}")
        if args.command in {"index", "sync"}:
            indexed, skipped = asyncio.run(index_snapshot_sources(inventory, extracted))
            print(f"indexed={len(indexed)} skipped={len(skipped)}")
    except (OSError, ValueError, PolicyCorpusError) as exc:
        print(f"policy_snapshot_error={exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
