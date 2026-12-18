"""Asynchronous QThread workers for yt-dlp management, metadata, and downloads."""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import subprocess
import threading
from typing import Optional

import requests
from PySide6.QtCore import QThread, Signal

from core.thumbnailer import generate_video_thumbnail
from core.ytdlp_manager import (
    DownloadOptions,
    YtDlpManager,
    parse_timecode,
    sanitize_filename,
    strip_matching_extension,
)

# Regex patterns for yt-dlp and ffmpeg output parsing
_RE_YTDLP_PROGRESS = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)%"
    r"(?:\s+of\s+(?P<size>~?\s*\S+))?"
    r"(?:\s+at\s+(?P<speed>\S+))?"
    r"(?:\s+ETA\s+(?P<eta>\S+))?"
)
_RE_FFMPEG_TIME = re.compile(r"time=(?P<tc>\d{2}:\d{2}:\d{2}(?:\.\d+)?)")
_RE_FFMPEG_SPEED = re.compile(r"speed=\s*(?P<speed>\S+)")
_RE_DESTINATION = re.compile(
    r"(?:\[download\] Destination:|\[Merger\] Merging formats into|\[ExtractAudio\] Destination:|\[VideoRemuxer\] Remuxing video from .*? to|\[VideoConvertor\] Converting video from .*? to)\s+\"?(?P<path>.+?)\"?$"
)


def terminate_process_tree(proc: Optional[subprocess.Popen]) -> None:
    """Cleanly terminate a subprocess and all of its child processes (process group)."""
    if proc is None or proc.poll() is not None:
        return

    try:
        pgid = os.getpgid(proc.pid)
    except (ProcessLookupError, PermissionError, OSError):
        pgid = None

    try:
        if pgid is not None:
            os.killpg(pgid, signal.SIGTERM)
        else:
            proc.terminate()
    except (ProcessLookupError, PermissionError, OSError):
        pass

    try:
        proc.wait(timeout=2.0)
        return
    except subprocess.TimeoutExpired:
        pass

    try:
        if pgid is not None:
            os.killpg(pgid, signal.SIGKILL)
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass

    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        pass


class BinaryDownloadWorker(QThread):
    """Downloads the standalone Linux yt-dlp binary in the background."""

    progress = Signal(int, int)  # downloaded_bytes, total_bytes
    finished_ok = Signal(str)  # binary path
    failed = Signal(str)  # error message

    def __init__(self, manager: YtDlpManager, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """Request cancellation of the ongoing download."""
        self._cancel_event.set()

    def run(self) -> None:
        try:
            path = self._manager.download_binary(
                progress_callback=lambda done, total: self.progress.emit(done, total),
                cancel_event=self._cancel_event,
            )
            self.finished_ok.emit(str(path))
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except requests.RequestException as exc:
            self.failed.emit(
                f"Network error while downloading yt-dlp binary:\n{exc}"
            )
        except Exception as exc:
            self.failed.emit(f"Failed to install yt-dlp binary:\n{exc}")


class UpdateYtDlpWorker(QThread):
    """Runs `<yt-dlp> -U` asynchronously and reports version & update status."""

    log_line = Signal(str)
    finished_result = Signal(bool, str, str)  # success, version, message

    def __init__(self, manager: YtDlpManager, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._proc: Optional[subprocess.Popen] = None
        self._cancel_requested = False

    def cancel(self) -> None:
        self._cancel_requested = True
        terminate_process_tree(self._proc)

    def run(self) -> None:
        if not self._manager.is_installed():
            self.finished_result.emit(
                False, "", "yt-dlp binary is not installed yet."
            )
            return

        before_version = self._manager.get_version()
        cmd = self._manager.build_update_command()
        self.log_line.emit(f"$ {shlex.join(cmd)}")

        output_lines: list[str] = []
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
            assert self._proc.stdout is not None
            for raw_line in self._proc.stdout:
                line = raw_line.rstrip("\r\n")
                if line:
                    output_lines.append(line)
                    self.log_line.emit(line)
            returncode = self._proc.wait()
        except Exception as exc:
            self.log_line.emit(f"[Error] Failed to run yt-dlp update: {exc}")
            self.finished_result.emit(
                False, before_version, f"Failed to check for updates: {exc}"
            )
            return
        finally:
            self._proc = None

        if self._cancel_requested:
            self.finished_result.emit(
                False, before_version, "Update check was cancelled."
            )
            return

        self._manager.ensure_executable()
        after_version = self._manager.get_version() or before_version
        combined = "\n".join(output_lines)
        lower = combined.lower()

        if returncode != 0:
            detail = output_lines[-1] if output_lines else f"Exit code {returncode}"
            self.finished_result.emit(
                False,
                after_version,
                f"yt-dlp update check failed (current version: {after_version or 'unknown'}).\n{detail}",
            )
            return

        if "up to date" in lower or (
            before_version and after_version and before_version == after_version and "updated yt-dlp" not in lower
        ):
            msg = (
                f"yt-dlp is already up to date (version {after_version})."
                if after_version
                else "yt-dlp is already up to date."
            )
        else:
            if before_version and after_version and before_version != after_version:
                msg = f"Updated yt-dlp from {before_version} to {after_version}."
            elif after_version:
                msg = f"yt-dlp was updated successfully (version {after_version})."
            else:
                msg = "yt-dlp was updated successfully."

        self.finished_result.emit(True, after_version, msg)


class MetadataWorker(QThread):
    """Fetches video metadata via `yt-dlp -J --no-playlist` and downloads thumbnail."""

    log_line = Signal(str)
    metadata_ready = Signal(dict)
    thumbnail_ready = Signal(bytes)
    failed = Signal(str)

    def __init__(
        self,
        manager: YtDlpManager,
        url: str,
        cookies_browser: str = "None",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._url = url.strip()
        self._cookies_browser = cookies_browser
        self._proc: Optional[subprocess.Popen] = None
        self._cancel_requested = False

    def cancel(self) -> None:
        self._cancel_requested = True
        terminate_process_tree(self._proc)

    def _run_metadata_cmd(self, include_preview_format: bool) -> tuple[int, str, str]:
        cmd = self._manager.build_metadata_command(
            self._url,
            cookies_browser=self._cookies_browser,
            include_preview_format=include_preview_format,
        )
        self.log_line.emit(f"$ {shlex.join(cmd)}")
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, stderr = self._proc.communicate(timeout=60)
            returncode = self._proc.returncode
        except subprocess.TimeoutExpired:
            terminate_process_tree(self._proc)
            return -1, "", "Timed out while fetching video metadata (60s)."
        finally:
            self._proc = None
        return returncode, stdout or "", stderr or ""

    def run(self) -> None:
        if not self._manager.is_installed():
            self.failed.emit("yt-dlp binary is missing. Please install it first.")
            return

        try:
            rc, stdout, stderr = self._run_metadata_cmd(include_preview_format=True)
            if self._cancel_requested:
                return

            # Retry without -f if format selector caused an error on unusual extractors
            if rc != 0 and (
                "Requested format is not available" in stderr
                or not stdout.strip().startswith("{")
            ):
                if stderr.strip():
                    self.log_line.emit(
                        "[Info] Preview format selector unavailable; retrying full metadata query."
                    )
                rc, stdout, stderr = self._run_metadata_cmd(
                    include_preview_format=False
                )
                if self._cancel_requested:
                    return

            if stderr.strip():
                for line in stderr.strip().splitlines():
                    self.log_line.emit(line)

            if rc != 0:
                err_lines = [
                    line.strip()
                    for line in stderr.strip().splitlines()
                    if line.strip()
                ]
                err_msg = (
                    err_lines[-1]
                    if err_lines
                    else f"yt-dlp exited with code {rc} while loading metadata."
                )
                self.failed.emit(err_msg)
                return

            # Locate JSON object in stdout (handles any stray leading lines)
            raw_json = stdout.strip()
            json_start = raw_json.find("{")
            if json_start == -1:
                self.failed.emit("yt-dlp did not return valid JSON metadata.")
                return
            data = json.loads(raw_json[json_start:])

            # If a playlist wrapper was returned unexpectedly, take first entry
            if data.get("_type") == "playlist" and data.get("entries"):
                first = next((e for e in data["entries"] if e), None)
                if first:
                    data = first

            title = str(data.get("title") or "Untitled Video").strip()
            duration_sec = data.get("duration")
            try:
                duration_ms = max(0, int(round(float(duration_sec) * 1000)))
            except (TypeError, ValueError):
                duration_ms = 0

            thumbnail_url = str(data.get("thumbnail") or "").strip()
            if not thumbnail_url and isinstance(data.get("thumbnails"), list):
                thumbs = [
                    t.get("url")
                    for t in data["thumbnails"]
                    if isinstance(t, dict) and t.get("url")
                ]
                if thumbs:
                    thumbnail_url = str(thumbs[-1])

            preview_url, preview_headers = YtDlpManager.extract_preview_url(data)
            formats = data.get("formats") or []

            info = {
                "title": title,
                "safe_filename": sanitize_filename(title),
                "duration_ms": duration_ms,
                "thumbnail_url": thumbnail_url,
                "preview_url": preview_url,
                "preview_headers": preview_headers,
                "formats_count": len(formats),
                "uploader": str(data.get("uploader") or "").strip(),
                "extractor": str(data.get("extractor_key") or data.get("extractor") or "").strip(),
                "webpage_url": str(data.get("webpage_url") or self._url),
                "is_live": bool(data.get("is_live", False)),
            }
            self.metadata_ready.emit(info)

            # Fetch thumbnail bytes asynchronously for immediate fallback readiness
            if thumbnail_url and not self._cancel_requested:
                try:
                    resp = requests.get(
                        thumbnail_url,
                        timeout=(10, 20),
                        headers={"User-Agent": "ClipPull/1.0"},
                    )
                    resp.raise_for_status()
                    if not self._cancel_requested and resp.content:
                        self.thumbnail_ready.emit(resp.content)
                except requests.RequestException as exc:
                    self.log_line.emit(f"[Warning] Failed to download thumbnail: {exc}")

        except json.JSONDecodeError as exc:
            self.failed.emit(f"Failed to parse yt-dlp metadata JSON: {exc}")
        except Exception as exc:
            if not self._cancel_requested:
                self.failed.emit(f"Unexpected error while loading URL: {exc}")


class DownloadWorker(QThread):
    """Executes yt-dlp downloads and FFmpeg conversions asynchronously."""

    log_line = Signal(str)
    # percent (-1 = indeterminate, 0..100), speed_str, eta_str, stage_text
    progress_updated = Signal(float, str, str, str)
    finished_ok = Signal(str)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        manager: YtDlpManager,
        options: DownloadOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._options = options
        self._proc: Optional[subprocess.Popen] = None
        self._cancel_requested = False

    def cancel(self) -> None:
        """Terminate yt-dlp and any spawned ffmpeg child processes cleanly."""
        self._cancel_requested = True
        self.log_line.emit("[ClipPull] Cancelling download and terminating process tree...")
        terminate_process_tree(self._proc)

    def _iter_lines(self, stream):
        """Yield lines split on either '\\n' or '\\r' so progress updates stream live."""
        buf: list[str] = []
        while True:
            ch = stream.read(1)
            if not ch:
                if buf:
                    yield "".join(buf)
                break
            if ch in ("\n", "\r"):
                if buf:
                    yield "".join(buf)
                    buf.clear()
            else:
                buf.append(ch)

    def _parse_and_emit_progress(self, line: str) -> None:
        # 1. Standard yt-dlp download progress line
        match = _RE_YTDLP_PROGRESS.search(line)
        if match:
            try:
                pct = float(match.group("pct"))
            except ValueError:
                pct = 0.0
            speed = match.group("speed") or ""
            eta = match.group("eta") or ""
            if speed in ("Unknown", "N/A"):
                speed = ""
            if eta in ("Unknown", "N/A"):
                eta = ""
            self.progress_updated.emit(pct, speed, eta, "Downloading...")
            return

        # 2. FFmpeg progress line (common during --download-sections or re-encoding)
        ff_time = _RE_FFMPEG_TIME.search(line)
        if ff_time:
            elapsed_ms = parse_timecode(ff_time.group("tc"))
            target_ms = self._options.effective_duration_ms()
            speed_match = _RE_FFMPEG_SPEED.search(line)
            speed_txt = speed_match.group("speed") if speed_match else ""
            if elapsed_ms is not None and target_ms > 0:
                pct = min(99.5, (elapsed_ms / target_ms) * 100.0)
                self.progress_updated.emit(
                    pct, speed_txt, "", "Processing with FFmpeg..."
                )
            else:
                self.progress_updated.emit(
                    -1.0, speed_txt, "", "Processing with FFmpeg..."
                )
            return

        # 3. Stage notifications
        if line.startswith("[Merger]"):
            self.progress_updated.emit(-1.0, "", "", "Merging video and audio...")
        elif line.startswith("[ExtractAudio]"):
            self.progress_updated.emit(-1.0, "", "", "Extracting audio with FFmpeg...")
        elif line.startswith("[VideoRemuxer]") or line.startswith("[VideoConvertor]"):
            self.progress_updated.emit(-1.0, "", "", "Converting container with FFmpeg...")
        elif line.startswith("[Fixup"):
            self.progress_updated.emit(-1.0, "", "", "Finalizing media container...")

    def run(self) -> None:
        if not self._manager.is_installed():
            self.failed.emit("yt-dlp binary is not installed.")
            return

        os.makedirs(self._options.output_dir, exist_ok=True)
        cmd = self._manager.build_download_command(self._options)
        self.log_line.emit(f"$ {shlex.join(cmd)}")
        self.progress_updated.emit(0.0, "", "", "Starting yt-dlp...")

        last_error_line = ""
        last_destination = ""

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
            assert self._proc.stdout is not None
            for line in self._iter_lines(self._proc.stdout):
                clean = line.strip()
                if not clean:
                    continue
                self.log_line.emit(clean)
                self._parse_and_emit_progress(clean)

                if clean.startswith("ERROR:"):
                    last_error_line = clean
                dest_match = _RE_DESTINATION.search(clean)
                if dest_match:
                    last_destination = dest_match.group("path").strip()

            returncode = self._proc.wait()
        except Exception as exc:
            if self._cancel_requested:
                self.cancelled.emit()
                return
            self.log_line.emit(f"[Error] Download execution failed: {exc}")
            self.failed.emit(f"Download process failed: {exc}")
            return
        finally:
            self._proc = None

        if self._cancel_requested:
            self.log_line.emit("[ClipPull] Download cancelled.")
            self.cancelled.emit()
            return

        if returncode != 0:
            err = (
                last_error_line
                or f"Download failed with exit code {returncode}. Check the log panel for details."
            )
            self.log_line.emit(f"[ClipPull] Process exited with code {returncode}.")
            self.failed.emit(err)
            return

        output_file = last_destination
        if not output_file or not os.path.isfile(output_file):
            fmt = self._options.output_format.lower()
            safe_stem = sanitize_filename(
                strip_matching_extension(self._options.output_filename, fmt)
            )
            candidate = os.path.join(self._options.output_dir, f"{safe_stem}.{fmt}")
            if os.path.isfile(candidate):
                output_file = candidate

        if (
            self._options.media_mode != "Audio Only"
            and output_file
            and os.path.isfile(output_file)
        ):
            self.progress_updated.emit(99.8, "", "", "Generating thumbnail preview...")
            thumb_path = generate_video_thumbnail(output_file)
            if thumb_path:
                self.log_line.emit(f"[ClipPull] Generated file manager thumbnail: {thumb_path}")

        self.progress_updated.emit(100.0, "", "", "Completed")
        summary = output_file if output_file else self._options.output_dir
        self.log_line.emit(f"[ClipPull] Finished successfully: {summary}")
        self.finished_ok.emit(summary)
