"""The agent's installer, as one file that already knows whose computer it is for.

The installer itself is the same for everybody. A link for one computer is written behind its end,
where Windows and the installer ignore it and the agent finds it. A code-signing certificate covers
the whole file, so once the installer is signed, the link has to travel in another way.
"""

import asyncio
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.logging import get_logger

# The version in desktop-agent/Directory.Build.props. CI publishes its installer from main.
AGENT_VERSION = "0.8.0"
RELEASED = (
    "https://github.com/Petal-Automations/monitoring-tool/releases/download/"
    f"agent-v{AGENT_VERSION}/WorkPulseAgent-{AGENT_VERSION}.exe"
)
# The agent looks for this in the last bytes of the file: SetupFile.cs.
MARK = b"\nWORKPULSE-LINK:"

_CHUNK = 256 * 1024
_LARGEST = 300 * 1024 * 1024
_fetching = asyncio.Lock()
_log = get_logger(__name__)


async def find() -> Path:
    """The installer on this server's disk. The first request fetches it."""
    source = get_settings().agent_installer or RELEASED
    if not source.startswith("https://"):
        path = Path(source)
        if not await asyncio.to_thread(path.is_file):
            _log.error("agent_installer_missing", source=source)
            raise _missing()
        return path
    path = Path(tempfile.gettempdir()) / f"workpulse-agent-{AGENT_VERSION}.exe"
    async with _fetching:
        if not path.is_file():
            await _fetch(source, path)
    return path


def _missing() -> ApiError:
    return ApiError(
        503,
        "installer_missing",
        "The agent file is not available on this server right now. Try again in a few minutes.",
    )


async def _fetch(source: str, path: Path) -> None:
    part = path.with_suffix(".part")
    size = 0
    try:
        async with (
            httpx2.AsyncClient(follow_redirects=True, timeout=30) as client,
            client.stream("GET", source) as answer,
        ):
            answer.raise_for_status()
            with part.open("wb") as file:
                async for chunk in answer.aiter_bytes(_CHUNK):
                    size += len(chunk)
                    if size > _LARGEST:
                        raise ValueError("the installer is too large")
                    file.write(chunk)
        with part.open("rb") as file:
            if file.read(2) != b"MZ":
                raise ValueError("this is not a Windows program")
        part.replace(path)
    except (httpx2.HTTPError, OSError, ValueError) as exc:
        part.unlink(missing_ok=True)
        _log.error("agent_installer_not_fetched", source=source, reason=repr(exc))
        raise _missing() from exc
    _log.info("agent_installer_fetched", source=source, size=size)


def size_with_link(path: Path, link: str) -> int:
    return path.stat().st_size + len(MARK) + len(link.encode())


async def with_link(path: Path, link: str) -> AsyncIterator[bytes]:
    with path.open("rb") as file:
        while chunk := await asyncio.to_thread(file.read, _CHUNK):
            yield chunk
    yield MARK + link.encode()
