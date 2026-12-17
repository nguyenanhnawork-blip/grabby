<p align="center">
  <img src="assets/icon.svg" width="96" alt="Grabby icon">
</p>

<h1 align="center">Grabby</h1>

<p align="center">A clean little macOS app for saving videos and audio from YouTube, Instagram, Facebook, Pinterest, Vimeo, TikTok, X and 1,000+ other sites.<br>Built for editors and creatives who collect references in bulk.</p>

<p align="center">
  <a href="https://github.com/nguyenanhnawork-blip/grabby/releases/latest"><b>Download for macOS</b></a>
</p>

<p align="center">
  <img src="assets/screenshot.jpg" width="680" alt="Grabby downloading a batch of videos">
</p>

---

## Features

- **Paste many links at once.** Drop in a batch of references, one per line, and press <kbd>⌘</kbd><kbd>↵</kbd>.
- **Choose where each batch goes.** A save dialog asks for a location and an optional subfolder (e.g. `Client — Moodboard`), shows recent folders, and remembers your last choice. Tick *Don’t ask again* to skip it.
- **Edit‑ready files.** *Edit‑ready (H.264)* prefers H.264 + AAC MP4 so clips open straight away in Premiere, Final Cut and QuickTime. Turn it off to get 4K from YouTube (VP9/AV1).
- **Video or audio.** MP4 up to 4K, or MP3 / M4A.
- **Whole playlists**, live progress, speed and time left, retry and cancel, *Reveal in Finder*.
- **Smart Vimeo handling.** `vimeo.com/…` links are fetched through the public player, so most videos work without signing in.
- **Native Mac app** with its own window, light and dark mode, and a standard menu bar. Everything runs locally on your Mac.

## Requirements

- macOS 12 or later (Apple Silicon or Intel)
- [Homebrew](https://brew.sh) with `yt-dlp` and `ffmpeg` (Homebrew’s `yt-dlp` also installs the Python that Grabby uses)
- To build from source: Xcode Command Line Tools (`xcode-select --install`)

## Install

### Option A: download the app

1. Install the download engine (one time):
   ```bash
   brew install yt-dlp ffmpeg
   ```
2. Download **Grabby.zip** from the [latest release](https://github.com/nguyenanhnawork-blip/grabby/releases/latest), unzip it, and move **Grabby.app** to **Applications**.
3. The app isn’t notarized by Apple, so the first launch is blocked. Allow it once in either of two ways:
   - Open **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to Grabby, or
   - run `xattr -dr com.apple.quarantine /Applications/Grabby.app` in Terminal.

### Option B: build from source

```bash
git clone https://github.com/nguyenanhnawork-blip/grabby.git
cd grabby
./build.sh --install     # builds dist/Grabby.app and copies it to /Applications
```

Run `./build.sh` without `--install` to only build `dist/Grabby.app`.

The app is ad‑hoc signed. Because you build it on your own Mac, Gatekeeper won’t block it.

## Run in a browser instead

The UI is a small local web server, so you can also run it without building the app:

```bash
python3 server/app.py          # opens http://127.0.0.1:17865
```

## How it works

```
Grabby.app (Swift, AppKit + WKWebView)
  └── starts server/app.py (Python standard library, 127.0.0.1:17865)
        └── runs yt-dlp + ffmpeg for each download
```

- `macos/main.swift`: the native window and menus, a native folder picker and clipboard bridge. It starts and stops the server.
- `server/app.py`: download queue, progress parsing, settings and friendly error messages. It has no pip dependencies.
- `server/index.html`: the whole UI (HTML/CSS/JS, no build step).
- Settings live in `~/Library/Application Support/Grabby/settings.json`; the log goes to `~/Library/Logs/Grabby.log`.

The server only listens on `127.0.0.1` and rejects requests from other origins.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| A site suddenly stops working | Click **Check for updates** at the bottom of the window (updates `yt-dlp`). |
| “Engine missing” / “ffmpeg missing” | `brew install yt-dlp ffmpeg` |
| “Private or requires signing in” | The video isn’t public, so Grabby can’t download it. |
| “DRM‑protected” | The video is copy‑protected, so it can’t be downloaded. |
| App shows “Grabby stopped unexpectedly” | Another program may be using port 17865. See `~/Library/Logs/Grabby.log`. |

## Responsible use

Grabby is a personal tool for saving media you own or have permission to use, such as references for your own work. Respect copyright and each platform’s terms of service.

## Credits

Powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org).

## License

[MIT](LICENSE)
