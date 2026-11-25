"""
scripts/scan_offline_ui.py — Static offline, Thai typography, and API narrative safety scanner.

Checks:
1. No 'googleapis', 'gstatic', 'cdn', or 'http(s)://' in any HTML or CSS file under frontend/ (excluding node_modules).
2. No external 'http(s)://' URLs in frontend/src/**/*.{ts,tsx}.
3. All required self-hosted .woff2 subsets (thai + latin) exist in frontend/public/fonts/.
4. No 'font-style: italic' anywhere in frontend/src/styles/ and 'font-style: normal' is enforced on em/i.
5. Every FastAPI module under api/ routes narrative generation through api/llm_service.py
   with allow_fallback_narrative=False enforced (never masking real LLM errors with fallback prose).
"""

import os
import re
import sys
from typing import List, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import paths

FRONTEND_DIR = os.path.join(paths.BASE_DIR, "frontend")
API_DIR = os.path.join(paths.BASE_DIR, "api")

FORBIDDEN_PATTERNS = [
    (re.compile(r"googleapis", re.IGNORECASE), "googleapis reference"),
    (re.compile(r"gstatic", re.IGNORECASE), "gstatic reference"),
    (re.compile(r"\bcdn\b|cdnjs|jsdelivr|unpkg", re.IGNORECASE), "CDN reference"),
    (re.compile(r"https?://", re.IGNORECASE), "external http(s):// URL"),
]

REQUIRED_FONT_FILES = [
    "noto-sans-thai-thai-400-normal.woff2",
    "noto-sans-thai-latin-400-normal.woff2",
    "noto-sans-thai-thai-600-normal.woff2",
    "noto-sans-thai-latin-600-normal.woff2",
    "noto-serif-thai-thai-400-normal.woff2",
    "noto-serif-thai-latin-400-normal.woff2",
    "noto-serif-thai-thai-600-normal.woff2",
    "noto-serif-thai-latin-600-normal.woff2",
    "cinzel-latin-600-normal.woff2",
]


def scan_api_narrative_safety() -> Tuple[bool, List[str]]:
    """
    Ensure api/llm_service.py enforces allow_fallback_narrative=False and no other api/*.py file
    calls generate_narrative_response directly without allow_fallback_narrative=False.
    """
    errors: List[str] = []
    llm_service_path = os.path.join(API_DIR, "llm_service.py")
    if not os.path.isfile(llm_service_path):
        errors.append(f"Missing central API narrative gateway: {llm_service_path}")
    else:
        with open(llm_service_path, "r", encoding="utf-8") as fh:
            svc_src = fh.read()
        if "allow_fallback_narrative=False" not in svc_src:
            errors.append("api/llm_service.py must pass allow_fallback_narrative=False")

    for root, dirs, files in os.walk(API_DIR):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fname in files:
            if not fname.endswith(".py"):
                continue
            full_path = os.path.join(root, fname)
            if os.path.abspath(full_path) == os.path.abspath(llm_service_path):
                continue
            rel_path = os.path.relpath(full_path, paths.BASE_DIR)
            with open(full_path, "r", encoding="utf-8") as fh:
                src = fh.read()
            if "generate_narrative_response" in src and "allow_fallback_narrative=False" not in src:
                errors.append(
                    f"{rel_path}: direct generate_narrative_response reference without allow_fallback_narrative=False "
                    "(use api.llm_service.generate_api_narrative instead)"
                )

    return len(errors) == 0, errors


def scan_frontend_offline_compliance() -> Tuple[bool, List[str]]:
    errors: List[str] = []

    if not os.path.isdir(FRONTEND_DIR):
        return False, [f"frontend directory not found at {FRONTEND_DIR}"]

    # 1. Check required self-hosted woff2 files (both Thai & Latin subsets)
    fonts_dir = os.path.join(FRONTEND_DIR, "public", "fonts")
    for req_font in REQUIRED_FONT_FILES:
        fpath = os.path.join(fonts_dir, req_font)
        if not os.path.isfile(fpath) or os.path.getsize(fpath) < 1000:
            errors.append(f"Missing or empty self-hosted font file: {fpath}")

    # 2. Walk frontend/ (excluding node_modules) and scan HTML, CSS, TS, TSX
    for root, dirs, files in os.walk(FRONTEND_DIR):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in (".html", ".css", ".ts", ".tsx"):
                continue
            # Skip vite.config.ts dev proxy target (127.0.0.1:8000) while still checking googleapis/cdn
            is_vite_cfg = (fname == "vite.config.ts")
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, paths.BASE_DIR)
            with open(full_path, "r", encoding="utf-8") as fh:
                content = fh.read()

            for regex, label in FORBIDDEN_PATTERNS:
                if is_vite_cfg and label == "external http(s):// URL":
                    # Only allow local 127.0.0.1 / localhost in vite dev proxy config
                    cleaned = re.sub(r"http://(?:127\.0\.0\.1|localhost):\d+", "", content)
                    if regex.search(cleaned):
                        errors.append(f"{rel_path}: forbidden {label}")
                    continue
                m = regex.search(content)
                if m:
                    errors.append(f"{rel_path}: forbidden {label} ('{m.group(0)}')")

            if ext == ".css" and re.search(r"font-style\s*:\s*italic", content, re.IGNORECASE):
                errors.append(f"{rel_path}: forbidden 'font-style: italic' rule found")

    tokens_path = os.path.join(FRONTEND_DIR, "src", "styles", "tokens.css")
    if os.path.isfile(tokens_path):
        with open(tokens_path, "r", encoding="utf-8") as tf:
            tokens_css = tf.read()
        if "font-style: normal" not in tokens_css:
            errors.append("frontend/src/styles/tokens.css: missing global font-style: normal guard")
    else:
        errors.append("Missing frontend/src/styles/tokens.css")

    return len(errors) == 0, errors


if __name__ == "__main__":
    ok_fe, issues_fe = scan_frontend_offline_compliance()
    ok_api, issues_api = scan_api_narrative_safety()
    all_issues = issues_fe + issues_api
    if ok_fe and ok_api:
        print("OFFLINE, TYPOGRAPHY & API NARRATIVE SAFETY SCAN PASSED: 0 violations found.")
        sys.exit(0)
    print("SCAN FAILED:")
    for issue in all_issues:
        print("  -", issue)
    sys.exit(1)
