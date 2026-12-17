#!/usr/bin/env python3
"""Grabby — a local web UI for downloading videos, powered by yt-dlp + ffmpeg.

Run:  python3 app.py   then open http://127.0.0.1:17865
Standard library only; needs yt-dlp and ffmpeg (Homebrew).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST, PORT = "127.0.0.1", 17865
APP_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = Path.home() / "Downloads" / "Grabby"
EXTRA_PATHS = ["/opt/homebrew/bin", "/usr/local/bin"]
os.environ["PATH"] = os.pathsep.join(EXTRA_PATHS + [os.environ.get("PATH", "")])

YTDLP = shutil.which("yt-dlp")
FFMPEG = shutil.which("ffmpeg")
MAX_PARALLEL = 3

SETTINGS_FILE = Path.home() / "Library" / "Application Support" / "Grabby" / "settings.json"
settings_lock = threading.Lock()


def load_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except Exception:
        data = {}
    data.setdefault("folder", str(DOWNLOAD_DIR))
    data.setdefault("recent", [])
    data.setdefault("subfolder", "")
    data.setdefault("ask", True)
    data.setdefault("options", {})
    return data


def save_settings(**kw):
    with settings_lock:
        data = load_settings()
        data.update(kw)
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        return data


def remember_folder(folder):
    data = load_settings()
    recent = [folder] + [f for f in data["recent"] if f != folder and Path(f).is_dir()]
    save_settings(folder=folder, recent=recent[:6])


def safe_subfolder(name):
    """Clean a subfolder name: drop illegal characters and never escape via '..'."""
    parts = [re.sub(r'[\x00-\x1f:*?"<>|]', "", p).strip() for p in str(name or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p and p not in (".", "..")]
    return "/".join(parts)


def pick_folder(start):
    """Show Finder's folder picker; return the path, or None if cancelled."""
    start = start if Path(start).is_dir() else str(Path.home())
    script = ('activate\n'
              'return POSIX path of (choose folder with prompt "Choose where to save your downloads" '
              'default location (POSIX file %s))') % json.dumps(start)
    p = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    path = p.stdout.strip()
    return path.rstrip("/") or "/" if p.returncode == 0 and path else None


jobs = {}  # id -> dict
jobs_lock = threading.Lock()
slots = threading.Semaphore(MAX_PARALLEL)


def site_of(url, extractor=""):
    u = (extractor or url).lower()
    for key, name in [("youtu", "YouTube"), ("facebook", "Facebook"), ("fb.", "Facebook"),
                      ("instagram", "Instagram"), ("pinterest", "Pinterest"), ("pin.it", "Pinterest"),
                      ("vimeo", "Vimeo"), ("tiktok", "TikTok"), ("twitter", "X"), ("x.com", "X")]:
        if key in u:
            return name
    return extractor or "Web"


VIMEO_RE = re.compile(r"^https?://(?:www\.)?vimeo\.com/(?:(?:channels|groups)/[^/]+/(?:videos/)?)?(\d{5,})(?:/([0-9a-f]{6,}))?(?:[/?#].*)?$", re.I)


def normalize_url(url):
    """Vimeo requires login for vimeo.com/ID pages but not for the player URL."""
    m = VIMEO_RE.match(url)
    if m:
        vid, h = m.groups()
        h = h or (re.search(r"[?&]h=([0-9a-f]+)", url) or [None, None])[1]
        return f"https://player.vimeo.com/video/{vid}" + (f"?h={h}" if h else "")
    return url


def build_args(opts):
    """yt-dlp arguments for the options chosen in the UI."""
    args = []
    mode = opts.get("mode", "video")
    if mode == "mp3":
        args += ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
    elif mode == "m4a":
        args += ["-f", "ba[ext=m4a]/ba/b", "-x", "--audio-format", "m4a"]
    else:
        sort = []
        height = str(opts.get("height", "max"))
        if height.isdigit():
            sort.append(f"res:{height}")
        if opts.get("h264", True):
            sort += ["vcodec:h264", "acodec:m4a"]
        args += ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
        if sort:
            args += ["-S", ",".join(sort)]
    if not opts.get("playlist"):
        args.append("--no-playlist")
    browser = opts.get("cookies") or ""
    if browser in ("chrome", "safari", "edge", "firefox", "brave"):
        args += ["--cookies-from-browser", browser]
    if opts.get("subs"):
        args += ["--write-subs", "--sub-langs", "vi,en.*", "--embed-subs"]
    return args


def update_job(jid, **kw):
    with jobs_lock:
        if jid in jobs:
            jobs[jid].update(kw)


def run_job(jid, url, opts):
    url = normalize_url(url)
    common = ["--color", "never", "--no-warnings"]
    if FFMPEG:
        common += ["--ffmpeg-location", FFMPEG]
    browser = opts.get("cookies") or ""
    cookie_args = ["--cookies-from-browser", browser] if browser in ("chrome", "safari", "edge", "firefox", "brave") else []

    # 1) Fetch metadata (title, thumbnail) for the queue card
    update_job(jid, status="info")
    try:
        info_cmd = [YTDLP, *common, *cookie_args, "-J", "--flat-playlist"]
        if not opts.get("playlist"):
            info_cmd.append("--no-playlist")
        p = subprocess.run(info_cmd + ["--", url], capture_output=True, text=True, timeout=120)
        if p.returncode == 0 and p.stdout.strip():
            info = json.loads(p.stdout)
            thumb = info.get("thumbnail") or (info.get("thumbnails") or [{}])[-1].get("url", "")
            count = len(info.get("entries") or []) if info.get("_type") == "playlist" else 0
            update_job(jid, title=info.get("title") or url, thumbnail=thumb,
                       duration=info.get("duration"), uploader=info.get("uploader") or info.get("channel") or "",
                       site=site_of(url, info.get("extractor_key", "")), count=count)
    except Exception:
        pass  # no metadata — still try to download

    # 2) Download
    with jobs_lock:
        if jobs[jid].get("cancelled"):
            jobs[jid]["status"] = "cancelled"
            return
    slots.acquire()
    try:
        with jobs_lock:
            if jobs[jid].get("cancelled"):
                jobs[jid]["status"] = "cancelled"
                return
        out_dir = Path(opts.get("_dir") or DOWNLOAD_DIR)
        out_dir.mkdir(parents=True, exist_ok=True)
        tmpl = "%(title).150B [%(id)s].%(ext)s"
        if opts.get("playlist"):
            tmpl = "%(playlist_title|Playlist).80B/%(playlist_index|0)03d - " + tmpl
        cmd = [YTDLP, *common, *build_args(opts),
               "-P", str(out_dir), "-o", tmpl,
               "--newline", "--progress", "--no-simulate", "--no-mtime",
               "--progress-template",
               "download:PROG %(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
               "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s",
               "--print", "after_move:FILE %(filepath)s",
               "--", url]
        update_job(jid, status="downloading", percent=0)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        update_job(jid, pid=proc.pid)
        files, errors, part = [], [], 0
        last_pct = -1.0
        for line in proc.stdout:
            line = line.rstrip()
            if line.startswith("PROG "):
                d, t, te, sp, eta = (line[5:].split("|") + ["NA"] * 5)[:5]
                num = lambda s: float(s) if s not in ("NA", "None", "") else None
                d, total, speed, eta = num(d), num(t) or num(te), num(sp), num(eta)
                pct = (d / total * 100) if (d is not None and total) else None
                if pct is not None and pct < last_pct - 50:
                    part += 1  # moved on to the next stream (video → audio)
                last_pct = pct if pct is not None else last_pct
                update_job(jid, percent=pct, speed=speed, eta=eta, part=part,
                           downloaded=d, total=total)
            elif line.startswith("FILE "):
                files.append(line[5:])
                update_job(jid, files=list(files))
            elif "[Merger]" in line or "[ExtractAudio]" in line or "[VideoConvertor]" in line:
                update_job(jid, status="processing")
            elif line.startswith("ERROR"):
                errors.append(line.replace("ERROR: ", "", 1))
        proc.wait()
        with jobs_lock:
            if jobs[jid].get("cancelled"):
                jobs[jid]["status"] = "cancelled"
                return
        if proc.returncode == 0 and files:
            update_job(jid, status="done", percent=100, files=files)
        elif files:
            update_job(jid, status="done", percent=100, files=files, error="; ".join(errors[-2:]))
        else:
            msg = errors[-1] if errors else f"Download failed (exit code {proc.returncode})."
            update_job(jid, status="error", error=friendly_error(msg))
    except Exception as e:
        update_job(jid, status="error", error=str(e))
    finally:
        slots.release()


def friendly_error(msg):
    m = msg.lower()
    if any(k in m for k in ("logged-in", "login", "log in", "sign in", "cookies", "private", "rate-limit", "rate limit")):
        return "This video is private or requires signing in, so it can’t be downloaded."
    if "drm" in m:
        return "This video is DRM‑protected and can’t be downloaded."
    if "unsupported url" in m:
        return "This link isn’t supported, or isn’t a video page."
    if "not available" in m or "removed" in m or "404" in m:
        return "This video is unavailable — removed, private, or blocked in your region."
    if "unable to extract" in m or "nsig" in m:
        return "The site recently changed. Click “Check for updates” at the bottom, then retry."
    return msg


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _same_origin(self):
        # Block other websites from calling this local API
        origin = self.headers.get("Origin")
        return origin in (None, f"http://{HOST}:{PORT}", f"http://localhost:{PORT}")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = (APP_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/jobs":
            with jobs_lock:
                data = [{k: v for k, v in j.items() if k != "pid"} for j in jobs.values()]
            self._json({"jobs": data})
        elif self.path == "/api/status":
            ver = ""
            if YTDLP:
                try:
                    ver = subprocess.run([YTDLP, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
                except Exception:
                    pass
            self._json({"ytdlp": ver, "ffmpeg": bool(FFMPEG), "folder": load_settings()["folder"]})
        elif self.path == "/api/settings":
            data = load_settings()
            data["recent"] = [f for f in data["recent"] if Path(f).is_dir()]
            data["home"] = str(Path.home())
            self._json(data)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._same_origin():
            return self.send_error(403)
        try:
            data = self._body()
        except Exception:
            return self._json({"error": "bad json"}, 400)

        if self.path == "/api/download":
            if not YTDLP:
                return self._json({"error": "Engine missing. Run: brew install yt-dlp"}, 500)
            urls = [u.strip() for u in str(data.get("urls", "")).split() if u.strip().startswith("http")]
            if not urls:
                return self._json({"error": "No valid links found — links should start with http."}, 400)
            opts = dict(data.get("options") or {})
            folder = str(data.get("folder") or load_settings()["folder"])
            if not os.path.isabs(folder):
                return self._json({"error": "That save location isn’t valid."}, 400)
            sub = safe_subfolder(data.get("subfolder"))
            out_dir = Path(folder) / sub if sub else Path(folder)
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                return self._json({"error": f"Couldn’t create the folder: {e}"}, 400)
            opts["_dir"] = str(out_dir)
            if not data.get("retry"):
                remember_folder(folder)
                save_settings(subfolder=sub, options={k: v for k, v in opts.items() if not k.startswith("_")},
                              ask=bool(data.get("ask", True)))
            ids = []
            for url in urls:
                jid = uuid.uuid4().hex[:10]
                with jobs_lock:
                    jobs[jid] = {"id": jid, "url": url, "title": url, "site": site_of(url), "status": "queued",
                                 "percent": 0, "created": time.time(), "mode": opts.get("mode", "video"),
                                 "files": [], "dir": str(out_dir), "options": {k: v for k, v in opts.items() if not k.startswith("_")}}
                threading.Thread(target=run_job, args=(jid, url, opts), daemon=True).start()
                ids.append(jid)
            return self._json({"ids": ids})

        if self.path == "/api/cancel":
            jid = data.get("id")
            with jobs_lock:
                job = jobs.get(jid)
                if job:
                    job["cancelled"] = True
                    pid = job.get("pid")
            if job and pid and job.get("status") in ("downloading", "processing"):
                try:
                    os.kill(pid, 15)
                except Exception:
                    pass
            return self._json({"ok": True})

        if self.path == "/api/clear":
            with jobs_lock:
                for jid in [k for k, j in jobs.items() if j["status"] in ("done", "error", "cancelled")]:
                    del jobs[jid]
            return self._json({"ok": True})

        if self.path == "/api/open":
            # Only reveal files Grabby downloaded, or the chosen save folder
            target = str(data.get("file") or "")
            with jobs_lock:
                known = {f for j in jobs.values() for f in j.get("files", [])}
            if target and target in known and Path(target).exists():
                subprocess.Popen(["open", "-R", target])
            else:
                folder = Path(load_settings()["folder"])
                folder.mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["open", str(folder)])
            return self._json({"ok": True})

        if self.path == "/api/pick-folder":
            path = pick_folder(str(data.get("start") or load_settings()["folder"]))
            return self._json({"folder": path})

        if self.path == "/api/settings":
            upd = {}
            if "ask" in data:
                upd["ask"] = bool(data["ask"])
            if data.get("folder") and os.path.isdir(str(data["folder"])):
                remember_folder(str(data["folder"]))
            if "subfolder" in data:
                upd["subfolder"] = safe_subfolder(data["subfolder"])
            return self._json(save_settings(**upd) if upd else load_settings())

        if self.path == "/api/update":
            brew = shutil.which("brew")
            real = os.path.realpath(YTDLP or "")
            if brew and ("Cellar" in real or "homebrew" in real.lower()):
                cmd = [brew, "upgrade", "yt-dlp"]
            else:
                cmd = [YTDLP, "-U"]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            out = (p.stdout + p.stderr).strip().splitlines()
            return self._json({"ok": p.returncode == 0, "log": "\n".join(out[-6:])})

        if self.path == "/api/quit":
            self._json({"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.3), shutdown()), daemon=True).start()
            return

        self.send_error(404)


def shutdown(code=0):
    """Stop any running downloads, then exit."""
    with jobs_lock:
        pids = [j.get("pid") for j in jobs.values() if j.get("status") in ("downloading", "processing")]
    for pid in pids:
        try:
            os.kill(pid, 15)
        except Exception:
            pass
    os._exit(code)


def watch_parent(pid):
    """When launched by Grabby.app, quit as soon as the app goes away (even after a crash)."""
    while True:
        time.sleep(2)
        try:
            os.kill(pid, 0)
        except OSError:
            shutdown()


def arg_value(name):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def main():
    import signal
    signal.signal(signal.SIGTERM, lambda *_: shutdown())
    parent = arg_value("--parent-pid")
    if parent and parent.isdigit():
        threading.Thread(target=watch_parent, args=(int(parent),), daemon=True).start()
    if not YTDLP:
        print("yt-dlp is missing. Install it with: brew install yt-dlp")
    if not FFMPEG:
        print("ffmpeg is missing (needed to merge video and audio). Install it with: brew install ffmpeg")
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        # Port busy: if it's Grabby already running, just open it
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/status", timeout=3) as r:
                if "ytdlp" in r.read().decode():
                    if "--no-browser" not in sys.argv:
                        webbrowser.open(f"http://{HOST}:{PORT}")
                    return
        except Exception:
            pass
        print(f"Port {PORT} is used by another program. Change PORT in app.py.")
        sys.exit(1)
    url = f"http://{HOST}:{PORT}"
    print(f"Grabby is running at {url}  (Ctrl+C to quit)")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
