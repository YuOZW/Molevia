from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore

WINDOWS_FILE_MIME_PREFIX = 'application/x-qt-windows-mime;value="FileName'


def normalize_local_file_path(path: str) -> str:
    text = str(path or '').strip()
    if not text:
        return ''
    return str(Path(text))


def _paths_from_urls(urls: object) -> list[str]:
    paths: list[str] = []
    try:
        iterator = list(urls or [])  # type: ignore[arg-type]
    except TypeError:
        return paths
    for url in iterator:
        try:
            if not url.isLocalFile():
                continue
            path = normalize_local_file_path(url.toLocalFile())
        except (AttributeError, RuntimeError, TypeError):
            continue
        if path:
            paths.append(path)
    return paths


def _decode_windows_file_payload(raw: bytes, *, wide: bool) -> list[str]:
    if not raw:
        return []
    encodings = ('utf-16-le', 'utf-16') if wide else ('mbcs', 'utf-8', 'cp932', 'latin-1')
    text = ''
    for encoding in encodings:
        try:
            text = raw.decode(encoding).strip('\x00\r\n ')
            break
        except (LookupError, UnicodeDecodeError):
            continue
    if not text:
        return []
    return [normalize_local_file_path(part) for part in text.replace('\r', '\n').split('\x00') for part in part.split('\n') if part.strip()]


def _paths_from_uri_list(raw: bytes) -> list[str]:
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        text = raw.decode('latin-1', errors='ignore')
    paths: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        url = QtCore.QUrl(line)
        if url.isLocalFile():
            path = normalize_local_file_path(url.toLocalFile())
            if path:
                paths.append(path)
    return paths


def event_mime_data(event: QtCore.QEvent) -> object | None:
    candidates: list[object] = []
    try:
        candidates.append(event.mimeData())  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError, TypeError):
        pass
    for attr in ('_molevia_mime_data', '_mime_data'):
        try:
            candidates.append(getattr(event, attr))
        except (AttributeError, RuntimeError):
            pass
    for candidate in candidates:
        if isinstance(candidate, QtCore.QMimeData):
            return candidate
        if callable(getattr(candidate, 'hasUrls', None)) and callable(getattr(candidate, 'urls', None)):
            return candidate
        if callable(getattr(candidate, 'formats', None)) and callable(getattr(candidate, 'data', None)):
            return candidate
    return None


def mime_local_file_paths(mime_data: object | None) -> list[str]:
    if mime_data is None:
        return []
    try:
        if callable(getattr(mime_data, 'hasUrls', None)) and mime_data.hasUrls():
            paths = _paths_from_urls(mime_data.urls())
            if paths:
                return paths
    except (AttributeError, RuntimeError, TypeError):
        pass
    paths: list[str] = []
    try:
        formats = list(mime_data.formats())  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError, TypeError):
        return paths
    for fmt in formats:
        try:
            raw = bytes(mime_data.data(fmt))  # type: ignore[attr-defined]
        except (AttributeError, RuntimeError, TypeError):
            continue
        if fmt == 'text/uri-list':
            paths.extend(_paths_from_uri_list(raw))
        elif fmt.startswith(WINDOWS_FILE_MIME_PREFIX):
            paths.extend(_decode_windows_file_payload(raw, wide='FileNameW' in fmt))
    return [path for index, path in enumerate(paths) if path and path not in paths[:index]]


def event_local_file_paths(event: QtCore.QEvent) -> list[str]:
    return mime_local_file_paths(event_mime_data(event))
