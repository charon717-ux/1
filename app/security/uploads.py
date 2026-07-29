from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from app.schemas.documents import ValidatedUpload


class FileValidationError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


ALLOWED_MIME_TYPES: dict[str, frozenset[str]] = {
    ".pdf": frozenset({"application/pdf"}),
    ".docx": frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    ".xlsx": frozenset({"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),
    ".md": frozenset({"text/markdown", "text/plain"}),
    ".txt": frozenset({"text/plain"}),
}

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}


@dataclass(frozen=True, slots=True)
class ArchiveLimits:
    max_entries: int = 2_000
    max_uncompressed_bytes: int = 50 * 1024 * 1024
    max_compression_ratio: float = 100.0


class UploadPolicy:
    def __init__(
        self,
        *,
        max_bytes: int = 10 * 1024 * 1024,
        max_archive_entries: int = 2_000,
        max_archive_uncompressed_bytes: int = 50 * 1024 * 1024,
        max_compression_ratio: float = 100.0,
    ) -> None:
        self.max_bytes = max_bytes
        self.archive_limits = ArchiveLimits(
            max_entries=max_archive_entries,
            max_uncompressed_bytes=max_archive_uncompressed_bytes,
            max_compression_ratio=max_compression_ratio,
        )

    def validate(
        self,
        *,
        filename: str,
        declared_mime: str,
        content: bytes,
    ) -> ValidatedUpload:
        normalized_filename = normalize_filename(filename)
        extension = Path(normalized_filename).suffix.lower()
        if extension not in ALLOWED_MIME_TYPES:
            raise FileValidationError(
                code="FILE_EXTENSION_NOT_ALLOWED",
                message="File extension is not supported",
                status_code=415,
            )
        if not content:
            raise FileValidationError(
                code="FILE_EMPTY",
                message="Uploaded file is empty",
                status_code=400,
            )
        if len(content) > self.max_bytes:
            raise FileValidationError(
                code="FILE_TOO_LARGE",
                message=f"File exceeds the {self.max_bytes} byte limit",
                status_code=413,
            )

        normalized_mime = declared_mime.split(";", maxsplit=1)[0].strip().lower()
        if normalized_mime not in ALLOWED_MIME_TYPES[extension]:
            raise FileValidationError(
                code="FILE_MIME_NOT_ALLOWED",
                message="Declared MIME type is not allowed for this extension",
                status_code=415,
            )

        detected_mime = _detect_content_mime(content)
        if detected_mime not in ALLOWED_MIME_TYPES[extension]:
            raise FileValidationError(
                code="FILE_CONTENT_MISMATCH",
                message="File content does not match its extension",
                status_code=415,
            )
        if extension in {".docx", ".xlsx"}:
            _validate_archive(content, self.archive_limits)

        return ValidatedUpload(
            filename=normalized_filename,
            extension=extension,
            declared_mime=normalized_mime,
            detected_mime=detected_mime,
            size_bytes=len(content),
            content_hash=hashlib.sha256(content).hexdigest(),
        )


def normalize_filename(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    normalized = unicodedata.normalize("NFKC", basename).strip().strip(".")
    suffix = Path(normalized).suffix.lower()
    stem = normalized[: -len(suffix)] if suffix else normalized
    stem = re.sub(r"[^\w.\- ]", "_", stem, flags=re.UNICODE).strip(" .")
    stem = re.sub(r"\s+", " ", stem)
    if not stem or stem.upper() in _WINDOWS_RESERVED_NAMES:
        stem = "document"
    available = max(1, 120 - len(suffix))
    return f"{stem[:available]}{suffix}"


def _detect_content_mime(content: bytes) -> str:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"PK\x03\x04"):
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = set(archive.namelist())
        except BadZipFile as exc:
            raise FileValidationError(
                code="FILE_CONTENT_MISMATCH",
                message="OOXML archive is invalid",
                status_code=415,
            ) from exc
        if "word/document.xml" in names:
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if "xl/workbook.xml" in names:
            return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return "application/zip"
    if b"\x00" not in content:
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
        else:
            return "text/plain"
    return "application/octet-stream"


def _validate_archive(content: bytes, limits: ArchiveLimits) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > limits.max_entries:
                _raise_archive_violation()
            total_uncompressed = 0
            for entry in entries:
                if entry.flag_bits & 0x1:
                    _raise_archive_violation()
                total_uncompressed += entry.file_size
                if total_uncompressed > limits.max_uncompressed_bytes:
                    _raise_archive_violation()
            ratio = total_uncompressed / max(len(content), 1)
            if ratio > limits.max_compression_ratio:
                _raise_archive_violation()
    except BadZipFile as exc:
        raise FileValidationError(
            code="ARCHIVE_SAFETY_VIOLATION",
            message="OOXML archive failed safety validation",
            status_code=400,
        ) from exc


def _raise_archive_violation() -> None:
    raise FileValidationError(
        code="ARCHIVE_SAFETY_VIOLATION",
        message="OOXML archive failed safety validation",
        status_code=400,
    )
