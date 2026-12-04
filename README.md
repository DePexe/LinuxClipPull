# LinuxClipPull

A native Linux desktop application (fully compatible with Wayland) built with Python 3 and PySide6 to download videos or visually trimmed clips from any site supported by `yt-dlp` and convert them via `FFmpeg`.

## Features

- **Native Wayland Support**: Uses `PySide6.QtMultimedia` (`QMediaPlayer`, `QVideoWidget`, `QAudioOutput`) with zero X11 hacks.
- **Self-Managed `yt-dlp` Binary**: Automatically downloads and manages the official standalone Linux `yt-dlp` binary at `~/.local/share/clippull/bin/yt-dlp`, with a built-in **Check for Updates (yt-dlp)** button.
- **Visual Range Trimmer**: Custom 3-handle timeline slider (Trim Start `In`, Trim End `Out`, and `Playhead`) with live frame seeking, editable `HH:MM:SS.ms` timecodes, **Set In/Out Here**, **Loop Selection**, and **Reset Trim**.
- **Automatic Thumbnail Fallback**: If a direct preview stream cannot be played by `QMediaPlayer`, LinuxClipPull seamlessly displays the video thumbnail while keeping timeline trimming fully functional.
- **Flexible Export Options**:
  - **Media Modes**: `Video + Audio`, `Video Only`, `Audio Only`
  - **Formats**: `MP4`, `MKV`, `WEBM`, `MOV` (with `Best` / `1080p` / `720p` / `480p` max resolution) and `MP3`, `WAV`, `FLAC`, `OPUS`, `M4A`
  - **Accurate Cut (Re-encode)** toggle (`--force-keyframes-at-cuts`) vs. fast keyframe-aligned cutting
  - **Browser Cookies** support (`Firefox`, `Chrome`, `Brave`, `Chromium`)
- **Responsive Async Execution**: Non-blocking metadata fetching and downloads with live progress, speed, ETA, clean process-tree cancellation (`yt-dlp` + `ffmpeg`), and a collapsible log output panel.

## Requirements

- Linux (Wayland or X11)
- `ffmpeg` installed in your system `PATH`:
  - **Ubuntu / Debian / Pop!_OS / Mint:** `sudo apt install ffmpeg`
  - **Fedora:** `sudo dnf install ffmpeg`
  - **Arch / Manjaro:** `sudo pacman -S ffmpeg`
  - **openSUSE:** `sudo zypper install ffmpeg`
- **Only if running/building from source:** Python 3.10+ (and `python3-venv` on Debian/Ubuntu: `sudo apt install python3-venv`)

> **Note:** You do **not** need to install `yt-dlp` manually — LinuxClipPull downloads and updates its own standalone binary at `~/.local/share/clippull/bin/yt-dlp`.

## Running a Precompiled Release Binary

If you downloaded the standalone `LinuxClipPull` binary from GitHub Releases:

1. Make it executable and launch it from a terminal:
   ```bash
   chmod +x LinuxClipPull
   ./LinuxClipPull
   ```
   *(Most Linux file managers will not run raw ELF binaries on double-click.)*
2. *(Optional)* To add it to your desktop application menu with its icon, move the binary to `~/.local/bin/LinuxClipPull`, copy `ui/assets/icon.png` to `~/.local/share/icons/hicolor/512x512/apps/linuxclippull.png`, and copy `linuxclippull.desktop` to `~/.local/share/applications/`.

## Setup & Run from Source

```bash
chmod +x setup.sh
./setup.sh
./venv/bin/python main.py
```

## Build Standalone Linux Executable & Desktop Launcher

To compile a standalone Linux binary and automatically install the application icon and desktop menu launcher:

```bash
chmod +x build.sh
./build.sh
```

This generates:
- Standalone executable: `dist/LinuxClipPull`
- Application icon: `~/.local/share/icons/hicolor/512x512/apps/linuxclippull.png`
- Desktop menu entry: `~/.local/share/applications/linuxclippull.desktop`

After building, you can open **LinuxClipPull** directly from your desktop app launcher (GNOME, COSMIC, KDE, etc.) or run `./dist/LinuxClipPull` from the terminal.

## Quick Usage

1. Launch **LinuxClipPull** (on first run, it automatically downloads `yt-dlp`).
2. Paste a video URL and click **Fetch**.
3. *(Optional)* Use the timeline handles (`In` / `Out`) or timecode fields to trim a specific clip, and toggle **Accurate Cut (Re-encode)** for frame-accurate cuts.
4. Choose the media mode, format, resolution, output folder, and *(if needed for private/age-restricted videos)* your browser under **Cookies**.
5. Click **Download**.

## Troubleshooting & Uninstall

- **App won't open on double-click:** Launch it from your desktop app menu (**LinuxClipPull**) or via terminal (`./dist/LinuxClipPull`).
- **Download fails on a recently updated site:** Click **Check for Updates (yt-dlp)** inside the app.
- **Remove desktop launcher & managed `yt-dlp`:**
  ```bash
  rm -f ~/.local/share/applications/linuxclippull.desktop
  rm -f ~/.local/share/icons/hicolor/512x512/apps/linuxclippull.png
  rm -rf ~/.local/share/clippull
  ```

## Credits & Acknowledgments

LinuxClipPull is built on top of great open-source projects:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Media extraction and downloading engine (Unlicense)
- [FFmpeg](https://ffmpeg.org/) — Video/audio trimming, muxing, and format conversion (LGPL/GPL)
- [PySide6 (Qt for Python)](https://doc.qt.io/qtforpython-6/) — Native Linux/Wayland GUI and multimedia framework (LGPLv3)
- [Requests](https://requests.readthedocs.io/) — HTTP library for Python (Apache 2.0)

UI color palette and component styling inspired by [Blender](https://www.blender.org/).

## License

This project is licensed under the [MIT License](LICENSE).
