"""PNG cards and the carousel PDF, drawn by a Chromium browser (Chrome, Edge, Brave, Chromium) running headless.

The person's own browser profile is never touched: every run gets a throwaway profile folder.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def find_browser() -> str | None:
    env = os.environ.get("AGENT_WRAPPED_BROWSER")
    cands = [env] if env else []
    if sys.platform == "win32":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                          os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          os.path.join(base, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                          os.path.join(base, "Chromium", "Application", "chrome.exe")]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        hit = shutil.which(name)
        if hit:
            cands.append(hit)
    return next((c for c in cands if c and os.path.isfile(c)), None)


def _run(browser: str, args: list[str], target: str) -> bool:
    profile = tempfile.mkdtemp(prefix="agent-wrapped-")
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
           "--disable-extensions", "--mute-audio", f"--user-data-dir={profile}", "--force-device-scale-factor=1",
           "--run-all-compositor-stages-before-draw", "--virtual-time-budget=5000", *args]
    try:
        subprocess.run(cmd, capture_output=True, timeout=90, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return os.path.isfile(target) and os.path.getsize(target) > 0


def screenshot(browser: str, html_path: str, png_path: str, width: int = 1080, height: int = 1350) -> bool:
    if os.path.exists(png_path):
        os.remove(png_path)
    url = Path(os.path.abspath(html_path)).as_uri()
    return _run(browser, [f"--window-size={width},{height}", f"--screenshot={os.path.abspath(png_path)}", url], png_path)


def pdf(browser: str, html_path: str, pdf_path: str) -> bool:
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    url = Path(os.path.abspath(html_path)).as_uri()
    return _run(browser, ["--no-pdf-header-footer", "--print-to-pdf-no-header", f"--print-to-pdf={os.path.abspath(pdf_path)}", url], pdf_path)


def render_all(browser: str, jobs: list[tuple[str, str]], deck_html: str | None, pdf_path: str | None) -> tuple[list[str], str | None]:
    """jobs: (card html, png path) pairs. Returns the PNGs made and the PDF path if it was made."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        ok = list(pool.map(lambda j: screenshot(browser, j[0], j[1]), jobs))
    made = [png for (_, png), good in zip(jobs, ok) if good]
    got_pdf = pdf_path if deck_html and pdf_path and pdf(browser, deck_html, pdf_path) else None
    return made, got_pdf
