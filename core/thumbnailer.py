"""Freedesktop thumbnail cache generator for downloaded video files."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Optional

_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv"}
_THUMBNAIL_TIERS = (
    ("x-large", 512),
    ("large", 256),
)


def _xdg_thumbnail_root() -> Path:
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg_cache) if xdg_cache else Path.home() / ".cache"
    return base / "thumbnails"


def _make_png_text_chunk(keyword: str, value: str) -> bytes:
    """Build a valid PNG tEXt chunk (Latin-1 key/value per PNG spec)."""
    payload = keyword.encode("latin-1", errors="ignore") + b"\x00" + value.encode("latin-1", errors="replace")
    chunk_type = b"tEXt"
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def _inject_png_metadata(png_bytes: bytes, metadata: dict[str, str]) -> bytes:
    """Insert Freedesktop tEXt chunks right before the PNG IEND chunk."""
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return png_bytes

    out = bytearray(png_bytes[:8])
    pos = 8
    total = len(png_bytes)
    inserted = False

    while pos + 12 <= total:
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        chunk_end = pos + 12 + length
        if chunk_end > total:
            return png_bytes
        chunk_type = png_bytes[pos + 4 : pos + 8]
        chunk_raw = png_bytes[pos:chunk_end]

        # Strip any pre-existing duplicate Thumb:: / Software tEXt chunks
        if chunk_type == b"tEXt":
            cdata = png_bytes[pos + 8 : pos + 8 + length]
            key = cdata.split(b"\x00", 1)[0].decode("latin-1", errors="ignore")
            if key in metadata:
                pos = chunk_end
                continue

        if chunk_type == b"IEND" and not inserted:
            for key, val in metadata.items():
                out.extend(_make_png_text_chunk(key, val))
            inserted = True

        out.extend(chunk_raw)
        pos = chunk_end

    return bytes(out)


def _render_frame_png(video_path: Path, output_png: Path, max_size: int) -> bool:
    """Render a PNG thumbnail frame using ffmpegthumbnailer or ffmpeg."""
    thumb_bin = shutil.which("ffmpegthumbnailer")
    if thumb_bin:
        try:
            proc = subprocess.run(
                [
                    thumb_bin,
                    "-i",
                    str(video_path),
                    "-o",
                    str(output_png),
                    "-s",
                    str(max_size),
                    "-c",
                    "png",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and output_png.is_file() and output_png.stat().st_size > 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return False

    scale_filter = (
        f"scale='if(gt(iw,ih),min({max_size},iw),-2)':'if(gt(iw,ih),-2,min({max_size},ih))'"
    )
    for seek in ("00:00:01", "00:00:00"):
        try:
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    seek,
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    scale_filter,
                    str(output_png),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and output_png.is_file() and output_png.stat().st_size > 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue

    return False


def _clear_fail_entries(thumb_root: Path, md5_name: str) -> None:
    """Remove any cached failure markers for this file across file managers."""
    fail_dir = thumb_root / "fail"
    if not fail_dir.is_dir():
        return
    try:
        for child in fail_dir.iterdir():
            candidate = child / md5_name if child.is_dir() else child
            if candidate.name == md5_name and candidate.is_file():
                try:
                    candidate.unlink()
                except OSError:
                    pass
    except OSError:
        pass


def generate_video_thumbnail(file_path: str | os.PathLike[str]) -> Optional[Path]:
    """Generate Freedesktop PNG thumbnails for a downloaded video file.

    Returns the path of the primary generated thumbnail, or None if skipped/failed.
    """
    try:
        video = Path(file_path).resolve()
        if not video.is_file():
            return None
        if video.suffix.lower() not in _VIDEO_EXTENSIONS:
            return None

        stat = video.stat()
        uri = video.as_uri()
        md5_hex = hashlib.md5(uri.encode("utf-8")).hexdigest()
        md5_name = f"{md5_hex}.png"

        mime_type = mimetypes.guess_type(video.name)[0] or "video/mp4"
        metadata = {
            "Thumb::URI": uri,
            "Thumb::MTime": str(int(stat.st_mtime)),
            "Thumb::Size": str(stat.st_size),
            "Thumb::Mimetype": mime_type,
            "Software": "LinuxClipPull",
        }

        thumb_root = _xdg_thumbnail_root()
        _clear_fail_entries(thumb_root, md5_name)

        primary_path: Optional[Path] = None

        for tier_name, max_size in _THUMBNAIL_TIERS:
            tier_dir = thumb_root / tier_name
            tier_dir.mkdir(parents=True, exist_ok=True)
            target_path = tier_dir / md5_name

            fd, tmp_name = tempfile.mkstemp(
                prefix=".clippull-thumb-", suffix=".png", dir=str(tier_dir)
            )
            os.close(fd)
            tmp_path = Path(tmp_name)

            try:
                if not _render_frame_png(video, tmp_path, max_size):
                    continue

                raw_png = tmp_path.read_bytes()
                tagged_png = _inject_png_metadata(raw_png, metadata)
                tmp_path.write_bytes(tagged_png)
                try:
                    os.chmod(tmp_path, 0o600)
                except OSError:
                    pass
                os.replace(tmp_path, target_path)
                if primary_path is None:
                    primary_path = target_path
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

        return primary_path
    except Exception:
        return None
