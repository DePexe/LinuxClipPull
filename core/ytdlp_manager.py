"""Self-managed yt-dlp binary manager and command builder for ClipPull."""

from __future__ import annotations

import os
import re
import shutil
import socket
import stat
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import requests
try:
    import urllib3.util.connection as _urllib3_conn

    # Avoid multi-minute TCP hangs on networks with broken IPv6 routing
    _urllib3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

YTDLP_DOWNLOAD_URL = (
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux"
)
YTDLP_BIN_DIR = Path.home() / ".local" / "share" / "clippull" / "bin"
YTDLP_BIN_PATH = YTDLP_BIN_DIR / "yt-dlp"
YTDLP_SOCKET_TIMEOUT = "15"

PREVIEW_FORMAT_SELECTOR = (
    "best[height<=480][ext=mp4][protocol^=http]/"
    "best[height<=480][protocol^=http]/"
    "bestvideo[height<=480][ext=mp4][protocol^=http]/"
    "bestvideo[height<=480][protocol^=http]/"
    "best[height<=480]/best/bestvideo[height<=480]/bestvideo"
)

BROWSER_CHOICES = ["None", "Firefox", "Chrome", "Brave", "Chromium"]
MEDIA_MODES = ["Video + Audio", "Video Only", "Audio Only"]
VIDEO_FORMATS = ["MP4", "MKV", "WEBM", "MOV"]
AUDIO_FORMATS = ["MP3", "WAV", "FLAC", "OPUS", "M4A"]
RESOLUTIONS = ["Best", "1080p", "720p", "480p"]

RESOLUTION_HEIGHT_MAP = {
    "Best": None,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
}


def is_ffmpeg_available() -> bool:
    """Return True if ffmpeg is available in the system PATH."""
    return shutil.which("ffmpeg") is not None


def default_output_directory() -> str:
    """Return ~/Videos if present, else ~/Downloads, else ~."""
    home = Path.home()
    for folder_name in ("Videos", "Downloads"):
        candidate = home / folder_name
        if candidate.is_dir():
            return str(candidate)
    return str(home)


def format_timecode(ms: int) -> str:
    """Format milliseconds into HH:MM:SS.mmm."""
    clamped = max(0, int(ms))
    total_seconds, millis = divmod(clamped, 1000)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def parse_timecode(text: str) -> Optional[int]:
    """Parse HH:MM:SS.mmm, MM:SS.mmm, or SS.mmm into milliseconds."""
    raw = text.strip()
    if not raw:
        return None

    parts = raw.split(":")
    if len(parts) > 3:
        return None

    try:
        if len(parts) == 3:
            hours = int(parts[0])
            minutes = int(parts[1])
            seconds = float(parts[2])
        elif len(parts) == 2:
            hours = 0
            minutes = int(parts[0])
            seconds = float(parts[1])
        else:
            hours = 0
            minutes = 0
            seconds = float(parts[0])
    except ValueError:
        return None

    if hours < 0 or minutes < 0 or seconds < 0:
        return None
    if len(parts) >= 2 and (minutes >= 60 or seconds >= 60):
        return None

    total_ms = int(round(((hours * 3600) + (minutes * 60) + seconds) * 1000))
    return max(0, total_ms)


def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Sanitize a media title into a safe Linux filename stem."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.strip(".")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    return cleaned or "clippull_video"


def strip_matching_extension(filename: str, target_ext: str) -> str:
    """Remove a trailing extension if it already matches target_ext."""
    stem = filename.strip()
    ext_suffix = f".{target_ext.lower().lstrip('.')}"
    if stem.lower().endswith(ext_suffix):
        stem = stem[: -len(ext_suffix)]
    return stem.strip() or "clippull_video"


@dataclass
class DownloadOptions:
    """Parameters describing a yt-dlp download and conversion job."""

    url: str
    output_dir: str
    output_filename: str
    media_mode: str = "Video + Audio"
    output_format: str = "MP4"
    resolution: str = "Best"
    cookies_browser: str = "None"
    in_ms: int = 0
    out_ms: int = 0
    duration_ms: int = 0
    accurate_cut: bool = False

    def is_trimmed(self) -> bool:
        """Return True when a sub-range of the media is selected."""
        if self.duration_ms <= 0:
            return self.out_ms > self.in_ms and self.out_ms > 0
        starts_after_zero = self.in_ms > 50
        ends_before_end = self.out_ms > 0 and self.out_ms < (self.duration_ms - 50)
        return (starts_after_zero or ends_before_end) and self.out_ms > self.in_ms

    def effective_duration_ms(self) -> int:
        """Return the expected output clip duration in milliseconds."""
        if self.is_trimmed():
            return max(0, self.out_ms - self.in_ms)
        return max(0, self.duration_ms)


class YtDlpManager:
    """Manages the standalone yt-dlp Linux binary and constructs CLI commands."""

    def __init__(self, binary_path: Optional[Path] = None) -> None:
        self.binary_path = Path(binary_path) if binary_path else YTDLP_BIN_PATH

    def is_installed(self) -> bool:
        """Return True if the standalone yt-dlp binary exists and is executable."""
        if not self.binary_path.is_file():
            return False
        if not os.access(self.binary_path, os.X_OK):
            self.ensure_executable()
        return os.access(self.binary_path, os.X_OK)

    def ensure_executable(self) -> None:
        """Ensure the standalone binary has executable permissions (chmod +x)."""
        if self.binary_path.is_file():
            current_mode = self.binary_path.stat().st_mode
            self.binary_path.chmod(
                current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
            )

    def download_binary(
        self,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Path:
        """Download the standalone Linux yt-dlp binary atomically."""
        self.binary_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.binary_path.with_suffix(".tmp")

        try:
            with requests.get(
                YTDLP_DOWNLOAD_URL,
                stream=True,
                timeout=(15, 60),
                headers={"User-Agent": "ClipPull/1.0"},
            ) as response:
                response.raise_for_status()
                total_bytes = int(response.headers.get("Content-Length", "0") or 0)
                downloaded = 0

                with open(tmp_path, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=65536):
                        if cancel_event is not None and cancel_event.is_set():
                            raise InterruptedError("Download cancelled by user.")
                        if not chunk:
                            continue
                        handle.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback is not None:
                            progress_callback(downloaded, total_bytes)

            if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
                raise RuntimeError("Downloaded yt-dlp binary is empty.")

            tmp_path.chmod(0o755)
            os.replace(tmp_path, self.binary_path)
            self.ensure_executable()
            return self.binary_path
        except Exception:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise

    def get_version(self, timeout: int = 15) -> str:
        """Return the installed yt-dlp version string, or empty string on error."""
        if not self.is_installed():
            return ""
        try:
            result = subprocess.run(
                [str(self.binary_path), "--version"],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return ""

    def build_update_command(self) -> list[str]:
        """Build the self-update command (<binary> -U)."""
        return [
            str(self.binary_path),
            "--force-ipv4",
            "--socket-timeout",
            YTDLP_SOCKET_TIMEOUT,
            "-U",
        ]

    def _format_cookies_browser_arg(self, cookies_browser: str) -> str:
        """Format --cookies-from-browser value, handling COSMIC/unknown DEs on Linux."""
        raw = cookies_browser.strip().lower()
        if not raw or raw == "none" or "+" in raw:
            return raw

        chromium_browsers = {"brave", "chrome", "chromium", "edge", "opera", "vivaldi"}
        base_browser = raw.split(":", 1)[0]
        if base_browser not in chromium_browsers:
            return raw

        # yt-dlp only auto-selects gnomekeyring/kwallet for a fixed list of desktops
        # and falls back to BASICTEXT on desktops like Pop!_OS COSMIC, failing v11 cookies.
        known_desktops = {
            "GNOME",
            "KDE",
            "XFCE",
            "CINNAMON",
            "X-CINNAMON",
            "MATE",
            "LXDE",
            "UNITY",
            "PANTHEON",
        }
        xdg_desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
        desktop_tokens = {tok.strip() for tok in xdg_desktop.split(":") if tok.strip()}
        if not (desktop_tokens & known_desktops):
            runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
            has_gnome_keyring = (
                bool(runtime_dir) and (Path(runtime_dir) / "keyring").exists()
            ) or shutil.which("gnome-keyring-daemon") is not None
            if has_gnome_keyring:
                if ":" in raw:
                    browser_part, rest = raw.split(":", 1)
                    return f"{browser_part}+gnomekeyring:{rest}"
                return f"{raw}+gnomekeyring"

        return raw

    def _build_js_runtime_args(self) -> list[str]:
        """Return --js-runtimes args if a supported JS runtime (e.g. deno) is available."""
        deno_candidates = [
            self.binary_path.parent / "deno",
            Path.home() / ".deno" / "bin" / "deno",
            Path.home() / ".local" / "bin" / "deno",
        ]
        for candidate in deno_candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return ["--js-runtimes", f"deno:{candidate}"]

        for runtime, exe_names in (
            ("deno", ("deno",)),
            ("node", ("node", "nodejs")),
            ("bun", ("bun",)),
            ("quickjs", ("qjs", "quickjs")),
        ):
            for exe in exe_names:
                found = shutil.which(exe)
                if found:
                    return ["--js-runtimes", f"{runtime}:{found}"]

        return []

    def build_metadata_command(
        self,
        url: str,
        cookies_browser: str = "None",
        include_preview_format: bool = True,
    ) -> list[str]:
        """Build the asynchronous metadata fetch command (yt-dlp -J --no-playlist)."""
        cmd = [
            str(self.binary_path),
            "--force-ipv4",
            "--socket-timeout",
            YTDLP_SOCKET_TIMEOUT,
            "-J",
            "--no-playlist",
            "--no-colors",
        ]
        cmd.extend(self._build_js_runtime_args())
        if include_preview_format:
            cmd.extend(["-f", PREVIEW_FORMAT_SELECTOR])
        if cookies_browser and cookies_browser != "None":
            cmd.extend(
                [
                    "--cookies-from-browser",
                    self._format_cookies_browser_arg(cookies_browser),
                ]
            )
        cmd.extend(["--", url])
        return cmd

    def build_download_command(self, opts: DownloadOptions) -> list[str]:
        """Build the full yt-dlp command for download, trim, and conversion."""
        fmt = opts.output_format.lower()
        height = RESOLUTION_HEIGHT_MAP.get(opts.resolution)
        h_filter = f"[height<={height}]" if height else ""

        safe_stem = sanitize_filename(
            strip_matching_extension(opts.output_filename, fmt)
        )
        output_template = os.path.join(opts.output_dir, f"{safe_stem}.%(ext)s")

        cmd = [
            str(self.binary_path),
            "--force-ipv4",
            "--socket-timeout",
            YTDLP_SOCKET_TIMEOUT,
            "--no-playlist",
            "--newline",
            "--progress",
            "--no-colors",
        ]
        cmd.extend(self._build_js_runtime_args())

        if opts.cookies_browser and opts.cookies_browser != "None":
            cmd.extend(
                [
                    "--cookies-from-browser",
                    self._format_cookies_browser_arg(opts.cookies_browser),
                ]
            )

        if opts.is_trimmed():
            start_tc = format_timecode(opts.in_ms)
            end_tc = format_timecode(opts.out_ms)
            cmd.extend(["--download-sections", f"*{start_tc}-{end_tc}"])
            if opts.accurate_cut:
                cmd.append("--force-keyframes-at-cuts")

        if opts.media_mode == "Audio Only":
            cmd.extend(
                [
                    "-f",
                    "bestaudio/best",
                    "-x",
                    "--audio-format",
                    fmt,
                    "--audio-quality",
                    "0",
                ]
            )
        elif opts.media_mode == "Video Only":
            cmd.extend(
                [
                    "-f",
                    f"bestvideo{h_filter}/best{h_filter}",
                ]
            )
            if fmt in ("mp4", "mov"):
                cmd.extend(["-S", "vcodec:h264,ext:mp4"])
            elif fmt == "webm":
                cmd.extend(["-S", "ext:webm"])
            cmd.extend(
                [
                    "--remux-video",
                    fmt,
                    "--postprocessor-args",
                    "VideoRemuxer+ffmpeg_o:-an",
                ]
            )
            if opts.is_trimmed():
                cmd.extend(["--postprocessor-args", "ffmpeg_o:-an"])
        else:
            # Video + Audio
            cmd.extend(
                [
                    "-f",
                    f"bestvideo{h_filter}+bestaudio/best{h_filter}",
                ]
            )
            if fmt in ("mp4", "mov"):
                cmd.extend(["-S", "vcodec:h264,acodec:aac,ext:mp4:m4a"])
            elif fmt == "webm":
                cmd.extend(["-S", "ext:webm"])
            cmd.extend(
                [
                    "--merge-output-format",
                    fmt,
                    "--remux-video",
                    fmt,
                ]
            )

        cmd.extend(["-o", output_template, "--", opts.url])
        return cmd

    @staticmethod
    def extract_preview_url(metadata: dict) -> tuple[str, dict]:
        """Extract a lightweight muxed preview stream URL from yt-dlp -J metadata."""
        top_url = metadata.get("url")
        top_vcodec = metadata.get("vcodec")
        top_acodec = metadata.get("acodec")
        top_proto = str(metadata.get("protocol", "")).lower()

        formats = metadata.get("formats") or []
        if (
            isinstance(top_url, str)
            and top_url.startswith(("http://", "https://"))
            and top_vcodec != "none"
            and top_proto in ("https", "http")
            and (top_acodec not in (None, "none") or not formats)
        ):
            return top_url, dict(metadata.get("http_headers") or {})

        candidates: list[tuple[int, int, int, int, int, str, dict]] = []
        for fmt in formats:
            url = fmt.get("url")
            if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                continue
            vcodec = fmt.get("vcodec")
            acodec = fmt.get("acodec")
            proto = str(fmt.get("protocol", "")).lower()
            ext = str(fmt.get("ext", "")).lower()
            if vcodec in (None, "none") or proto in ("mhtml", "none"):
                continue

            has_audio = 1 if acodec not in (None, "none") else 0
            height = int(fmt.get("height") or 0)
            within_480 = 1 if 0 < height <= 480 else (1 if height == 0 else 0)
            is_direct_http = 1 if proto in ("https", "http") else 0
            is_mp4 = 1 if ext == "mp4" else 0
            # Rank: muxed > <=480p > direct HTTP > mp4 > highest height within bucket
            score_height = height if height <= 480 else max(0, 480 - (height - 480))
            candidates.append(
                (
                    has_audio,
                    within_480,
                    is_direct_http,
                    is_mp4,
                    score_height,
                    url,
                    dict(fmt.get("http_headers") or {}),
                )
            )

        if candidates:
            candidates.sort(key=lambda item: item[:5], reverse=True)
            best = candidates[0]
            return best[5], best[6]

        if isinstance(top_url, str) and top_url.startswith(("http://", "https://")):
            return top_url, dict(metadata.get("http_headers") or {})

        return "", {}
