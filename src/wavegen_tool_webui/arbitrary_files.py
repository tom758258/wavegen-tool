"""Bounded host-owned temporary inputs for explicit browser file operations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
import re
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
    receipt: str | None = None


class InputFiles:
    """Standalone and sequence-owned staged CSVs; no caller paths."""

    def __init__(self):
        self.directory = TemporaryDirectory(prefix="wavegen-input-")
        self.staged: dict[int, StagedCsv] = {}
        self.workflow_staged: dict[str, StagedCsv] = {}
        self.pending_cleanup: set[Path] = set()
        self.receiving = False
        self.closed = False
        self.close_pending = False
        self.generation = 0
        self._review_tasks: set[asyncio.Task] = set()
        self._review_paths: dict[Path, int] = {}
        self._deferred_cleanup: set[Path] = set()

    @property
    def reviewing(self) -> bool:
        return bool(self._review_tasks)

    async def review(self, operation, *args, paths=()):
        # Retain each input until every background reader finishes, even if
        # a different tab revokes its token or completes a job using it.
        paths = tuple(set(paths))
        for path in paths:
            self._review_paths[path] = self._review_paths.get(path, 0) + 1
        task = asyncio.create_task(asyncio.to_thread(operation, *args))
        self._review_tasks.add(task)

        def completed(done):
            for path in paths:
                remaining = self._review_paths[path] - 1
                if remaining:
                    self._review_paths[path] = remaining
                else:
                    del self._review_paths[path]
                    if path in self._deferred_cleanup:
                        self._deferred_cleanup.discard(path)
                        try:
                            self.cleanup_path(path)
                        except FileInputError:
                            # The token is already revoked; retain the existing
                            # non-authorizing cleanup record for retry.
                            pass
            self._review_tasks.discard(done)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(completed)
        return await asyncio.shield(task)

    async def wait_reviews(self) -> None:
        while self._review_tasks:
            await asyncio.gather(
                *(asyncio.shield(task) for task in self._review_tasks),
                return_exceptions=True,
            )

    async def receive(
        self, chunks: AsyncIterable[bytes], *, revision: int, channel: int,
        check_current: Callable[[], None], model: str, sequence: bool = False,
        workflow: bool = False, receipt: str | None = None,
    ) -> dict:
        check_current()
        if self.closed or self.receiving:
            raise FileInputError("file_receive_busy")
        if receipt is not None and (
            not workflow or not re.fullmatch(r"receipt-[0-9a-f]{32}", receipt)
            or any(item.receipt == receipt for item in self.workflow_staged.values())
        ):
            raise FileInputError("invalid_file_token")
        if workflow and len(self.workflow_staged) >= 250:
            raise FileInputError("file_receive_busy")
        self.receiving = True
        token = secrets.token_urlsafe(32)
        keep = False
        created = False
        try:
            # A new CSV selection supersedes the previous staged input even
            # if the new bytes fail validation. Sequence import is independent.
            if not sequence and not workflow:
                self._discard(channel)
            # Never allocate another input while a previous deletion is unresolved.
            self._retry_cleanup()
            path = Path(self.directory.name) / token
            size = 0
            limit = MAX_SEQUENCE_BYTES if sequence else MAX_CSV_BYTES
            with path.open("xb") as stream:
                created = True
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
            staged = StagedCsv(token, revision, channel, path, result, receipt)
            if workflow:
                self.workflow_staged[token] = staged
            else:
                self.staged[channel] = staged
            keep = True
            return {"file_token": token, "inspection": result}
        except OSError as exc:
            raise FileInputError("file_storage_error") from exc
        finally:
            self.receiving = False
            if created and not keep:
                self.cleanup_path(path)

    def cleanup_path(self, path: Path) -> None:
        """Release an input after its receiving or Job owner is finished."""
        if path in self._review_paths:
            self._deferred_cleanup.add(path)
            return
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            self.pending_cleanup.add(path)
            raise FileInputError("file_cleanup_error") from exc
        self.pending_cleanup.discard(path)

    def _retry_cleanup(self) -> None:
        if self.close_pending:
            # A failed whole-directory deletion may include paths already
            # revoked from staging, or the directory itself. Do not allocate
            # new inputs until that entire cleanup is resolved.
            try:
                self.directory.cleanup()
                self.directory = TemporaryDirectory(prefix="wavegen-input-")
            except OSError as exc:
                raise FileInputError("file_cleanup_error") from exc
            self.pending_cleanup.clear()
            self.close_pending = False
        failed = False
        for path in tuple(self.pending_cleanup):
            try:
                self.cleanup_path(path)
            except FileInputError:
                failed = True
        if failed:
            raise FileInputError("file_cleanup_error")

    def resolve(self, token: str, revision: int, channel: int, *, workflow: bool = False) -> StagedCsv:
        if not isinstance(token, str) or not token.isascii():
            raise FileInputError("invalid_file_token")
        staged = self.workflow_staged.get(token) if workflow else self.staged.get(channel)
        if (not staged or staged.channel != channel or staged.revision != revision
                or not secrets.compare_digest(token, staged.token)):
            raise FileInputError("invalid_file_token")
        try:
            if not stat.S_ISREG(staged.path.lstat().st_mode):
                raise FileInputError("invalid_file_token")
        except OSError as exc:
            raise FileInputError("invalid_file_token") from exc
        return staged

    def release(self, token: str, revision: int, channel: int) -> None:
        # A receipt is only a discard handle, never an admission token.
        if isinstance(token, str) and re.fullmatch(r"receipt-[0-9a-f]{32}", token):
            item = next((item for item in self.workflow_staged.values()
                         if item.receipt == token), None)
            if item is None or item.revision != revision or item.channel != channel:
                raise FileInputError("invalid_file_token")
            token = item.token
        if isinstance(token, str) and token in self.workflow_staged:
            staged = self.resolve(token, revision, channel, workflow=True)
            del self.workflow_staged[token]
            self.cleanup_path(staged.path)
        else:
            self.resolve(token, revision, channel)
            self._discard(channel)

    def take(self, staged: StagedCsv) -> None:
        # Called synchronously after Job admission. The Job now owns cleanup.
        if staged.token in self.workflow_staged:
            del self.workflow_staged[staged.token]
        else:
            del self.staged[staged.channel]

    def _discard(self, channel: int) -> None:
        staged = self.staged.pop(channel, None)
        if staged is not None:
            # Revoke before deletion; failed paths have no authorizing token.
            self.cleanup_path(staged.path)

    def discard_old(self, revision: int) -> None:
        failed = False
        try:
            self._retry_cleanup()
        except FileInputError:
            failed = True
        for channel, staged in tuple(self.staged.items()):
            if staged.revision != revision:
                try:
                    self._discard(channel)
                except FileInputError:
                    failed = True
        for token, staged in tuple(self.workflow_staged.items()):
            if staged.revision != revision:
                del self.workflow_staged[token]
                try:
                    self.cleanup_path(staged.path)
                except FileInputError:
                    failed = True
        if failed:
            raise FileInputError("file_cleanup_error")

    def close(self) -> None:
        if self.closed:
            return
        if self.receiving or self.reviewing:
            raise FileInputError("file_receive_busy")
        # Revoke tokens, not ownership of the paths that still need deletion.
        if not self.close_pending:
            self.generation += 1
        self.close_pending = True
        self.pending_cleanup.update(item.path for item in self.staged.values())
        self.pending_cleanup.update(item.path for item in self.workflow_staged.values())
        self.staged.clear()
        self.workflow_staged.clear()
        try:
            self.directory.cleanup()
        except OSError as exc:
            raise FileInputError("file_cleanup_error") from exc
        self.pending_cleanup.clear()
        self.close_pending = False
        self.closed = True

    def retry_cleanup(self) -> None:
        self._retry_cleanup()

    def resume_after_failed_close(self) -> None:
        if self.closed:
            raise FileInputError("file_storage_error")
        if self.close_pending:
            # Other controls may resume, but _retry_cleanup still fences new
            # file allocations until deletion of the old directory succeeds.
            return
        try:
            if not Path(self.directory.name).exists():
                self.directory = TemporaryDirectory(prefix="wavegen-input-")
        except OSError as exc:
            raise FileInputError("file_storage_error") from exc
