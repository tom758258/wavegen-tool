"""Bounded host-owned temporary inputs for explicit browser file operations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import secrets
import stat
from tempfile import TemporaryDirectory

from wavegen_tool_core import inspect_arbitrary_csv, read_arbitrary_sequence_file, run_arbitrary

MAX_CSV_BYTES = 16_000_000 * 256
MAX_SEQUENCE_BYTES = 128 * 1024


class FileInputError(Exception):
    pass


@dataclass(frozen=True)
class StagedCsv:
    token: str
    revision: int
    channel: int
    path: Path
    inspection: dict


class InputFiles:
    """One staged CSV per channel, one incoming request, no caller paths."""

    def __init__(self):
        self.directory = TemporaryDirectory(prefix="wavegen-input-")
        self.staged: dict[int, StagedCsv] = {}
        self.receiving = False
        self.closed = False

    async def receive(
        self, chunks: AsyncIterable[bytes], *, revision: int, channel: int,
        check_current: Callable[[], None], model: str, sequence: bool = False,
    ) -> dict:
        check_current()
        if self.closed or self.receiving:
            raise FileInputError("file_receive_busy")
        self.receiving = True
        token = secrets.token_urlsafe(32)
        path = Path(self.directory.name) / token
        keep = False
        try:
            # A new CSV selection supersedes the previous staged input even
            # if the new bytes fail validation. Sequence import is independent.
            if not sequence:
                self._discard(channel)
            size = 0
            limit = MAX_SEQUENCE_BYTES if sequence else MAX_CSV_BYTES
            with path.open("xb") as stream:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > limit:
                        raise FileInputError("file_too_large")
                    stream.write(chunk)
            if not size:
                raise FileInputError("invalid_file_size")
            check_current()

            def inspect():
                if sequence:
                    document = read_arbitrary_sequence_file(path)
                    plan = run_arbitrary("configure-arbitrary-sequence", {
                        "channel": channel, "document": document,
                    }, model=model)
                    # Core supplies canonical playback defaults; preserve the
                    # version-one document, not the plan/SCPI representation.
                    return {
                        **document,
                        **{key: plan[key] for key in (
                            "sample_rate_hz", "amplitude_vpp", "offset_v", "load",
                        )},
                        **({"trigger_slope": plan["trigger_slope"]}
                           if "trigger_slope" in plan else {}),
                    }
                # Non-authorizing provenance, distinct from the single-use file token.
                return {**asdict(inspect_arbitrary_csv(path)), "source_id": secrets.token_hex(16)}

            task = asyncio.create_task(asyncio.to_thread(inspect))
            try:
                result = await asyncio.shield(task)
            except asyncio.CancelledError:
                # The worker still owns the path until Core finishes reading.
                try:
                    await task
                except Exception:
                    pass
                raise
            check_current()
            if self.closed:
                raise FileInputError("file_receive_busy")
            if sequence:
                return {"document": result}
            staged = StagedCsv(token, revision, channel, path, result)
            self.staged[channel] = staged
            keep = True
            return {"file_token": token, "inspection": result}
        except OSError as exc:
            raise FileInputError("file_storage_error") from exc
        finally:
            self.receiving = False
            if not keep:
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    raise FileInputError("file_cleanup_error") from exc

    def resolve(self, token: str, revision: int, channel: int) -> StagedCsv:
        staged = self.staged.get(channel)
        if (not staged or staged.revision != revision or not isinstance(token, str)
                or not token.isascii() or not secrets.compare_digest(token, staged.token)):
            raise FileInputError("invalid_file_token")
        try:
            if not stat.S_ISREG(staged.path.lstat().st_mode):
                raise FileInputError("invalid_file_token")
        except OSError as exc:
            raise FileInputError("invalid_file_token") from exc
        return staged

    def release(self, token: str, revision: int, channel: int) -> None:
        staged = self.resolve(token, revision, channel)
        try:
            staged.path.unlink(missing_ok=True)
        except OSError as exc:
            raise FileInputError("file_cleanup_error") from exc
        del self.staged[channel]

    def take(self, staged: StagedCsv) -> None:
        # Called synchronously after Job admission. The Job now owns cleanup.
        del self.staged[staged.channel]

    def _discard(self, channel: int) -> None:
        staged = self.staged.get(channel)
        if staged is None:
            return
        # Revoke before deletion. If the OS refuses cleanup, retain only an
        # inaccessible record for retry on a later selection/CSV or shutdown.
        self.staged[channel] = replace(staged, revision=-1)
        try:
            staged.path.unlink(missing_ok=True)
        except OSError as exc:
            raise FileInputError("file_cleanup_error") from exc
        del self.staged[channel]

    def discard_old(self, revision: int) -> None:
        failed = False
        for channel, staged in tuple(self.staged.items()):
            if staged.revision != revision:
                try:
                    self._discard(channel)
                except FileInputError:
                    failed = True
        if failed:
            raise FileInputError("file_cleanup_error")

    def close(self) -> None:
        self.closed = True
        self.directory.cleanup()
        self.staged.clear()
