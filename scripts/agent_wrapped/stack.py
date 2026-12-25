"""The tech stack for the local report: languages, frameworks and services, and the tools their agents ran.

- Languages: from the lines the agents wrote, by file extension.
- Frameworks, databases, cloud and test tools: from the dependency lists and config files of the projects they
  worked in (package.json, requirements.txt, go.mod, *.tf ...).
- Tools: from the first word of the commands their agents ran.

Every name comes from the fixed tables below, so a private package, project or folder name can never come out. Only
dependency names are read, never versions or anything else in the files. None of it is uploaded.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

from .allowlists import ALLOW, NOT_PROGRAMMING, language_of
from .engine.pp_common import SHELL_TOOLS
from .stats import is_edit, prompts_of

# ecosystem -> {dependency name: (display name, kind)}; a key ending in "*" matches as a prefix
NPM = {
    "react": ("React", "frontend"), "next": ("Next.js", "frontend"), "vue": ("Vue", "frontend"), "nuxt": ("Nuxt", "frontend"),
    "@angular/core": ("Angular", "frontend"), "svelte": ("Svelte", "frontend"), "@sveltejs/kit": ("SvelteKit", "frontend"),
    "solid-js": ("SolidJS", "frontend"), "astro": ("Astro", "frontend"), "@remix-run/react": ("Remix", "frontend"),
    "gatsby": ("Gatsby", "frontend"), "tailwindcss": ("Tailwind CSS", "frontend"), "@mui/material": ("Material UI", "library"),
    "@chakra-ui/react": ("Chakra UI", "library"), "antd": ("Ant Design", "library"), "bootstrap": ("Bootstrap", "library"),
    "styled-components": ("styled-components", "library"), "three": ("Three.js", "library"), "d3": ("D3", "library"),
    "gsap": ("GSAP", "library"), "framer-motion": ("Framer Motion", "library"), "motion": ("Motion", "library"),
    "@reduxjs/toolkit": ("Redux", "library"), "redux": ("Redux", "library"), "@tanstack/react-query": ("TanStack Query", "library"),
    "zustand": ("Zustand", "library"), "jquery": ("jQuery", "library"), "@radix-ui/*": ("Radix UI", "library"),
    "express": ("Express", "backend"), "fastify": ("Fastify", "backend"), "@nestjs/core": ("NestJS", "backend"),
    "koa": ("Koa", "backend"), "hono": ("Hono", "backend"), "@trpc/server": ("tRPC", "library"), "graphql": ("GraphQL", "library"),
    "@apollo/server": ("Apollo", "library"), "@apollo/client": ("Apollo", "library"), "socket.io": ("Socket.IO", "library"),
    "electron": ("Electron", "desktop"), "@tauri-apps/api": ("Tauri", "desktop"), "react-native": ("React Native", "mobile"),
    "expo": ("Expo", "mobile"), "@capacitor/core": ("Capacitor", "mobile"), "@ionic/core": ("Ionic", "mobile"),
    "prisma": ("Prisma", "database"), "@prisma/client": ("Prisma", "database"), "drizzle-orm": ("Drizzle", "database"),
    "typeorm": ("TypeORM", "database"), "sequelize": ("Sequelize", "database"), "mongoose": ("MongoDB", "database"),
    "mongodb": ("MongoDB", "database"), "pg": ("PostgreSQL", "database"), "postgres": ("PostgreSQL", "database"),
    "mysql2": ("MySQL", "database"), "mysql": ("MySQL", "database"), "redis": ("Redis", "database"), "ioredis": ("Redis", "database"),
    "better-sqlite3": ("SQLite", "database"), "@supabase/supabase-js": ("Supabase", "cloud"), "firebase": ("Firebase", "cloud"),
    "firebase-admin": ("Firebase", "cloud"), "@aws-sdk/*": ("AWS", "cloud"), "aws-sdk": ("AWS", "cloud"), "@azure/*": ("Azure", "cloud"),
    "@google-cloud/*": ("Google Cloud", "cloud"), "@vercel/*": ("Vercel", "cloud"), "@cloudflare/*": ("Cloudflare", "cloud"),
    "wrangler": ("Cloudflare", "cloud"), "jest": ("Jest", "testing"), "vitest": ("Vitest", "testing"),
    "@playwright/test": ("Playwright", "testing"), "playwright": ("Playwright", "testing"), "cypress": ("Cypress", "testing"),
    "mocha": ("Mocha", "testing"), "@testing-library/*": ("Testing Library", "testing"), "@storybook/*": ("Storybook", "testing"),
    "vite": ("Vite", "build"), "webpack": ("webpack", "build"), "turbo": ("Turborepo", "build"), "esbuild": ("esbuild", "build"),
    "openai": ("OpenAI SDK", "ai"), "@anthropic-ai/sdk": ("Anthropic SDK", "ai"), "ai": ("Vercel AI SDK", "ai"),
    "langchain": ("LangChain", "ai"), "@langchain/*": ("LangChain", "ai"), "@google/genai": ("Gemini SDK", "ai"),
    "@modelcontextprotocol/sdk": ("MCP", "ai"), "stripe": ("Stripe", "library"), "remotion": ("Remotion", "library"),
    "@remotion/*": ("Remotion", "library"),
}
PYPI = {
    "django": ("Django", "backend"), "fastapi": ("FastAPI", "backend"), "flask": ("Flask", "backend"),
    "starlette": ("Starlette", "backend"), "aiohttp": ("aiohttp", "library"), "tornado": ("Tornado", "backend"),
    "pydantic": ("Pydantic", "library"), "sqlalchemy": ("SQLAlchemy", "database"), "celery": ("Celery", "library"),
    "pymongo": ("MongoDB", "database"), "motor": ("MongoDB", "database"), "beanie": ("MongoDB", "database"),
    "psycopg": ("PostgreSQL", "database"), "psycopg2": ("PostgreSQL", "database"), "psycopg2-binary": ("PostgreSQL", "database"),
    "asyncpg": ("PostgreSQL", "database"), "pymysql": ("MySQL", "database"), "redis": ("Redis", "database"),
    "boto3": ("AWS", "cloud"), "azure-*": ("Azure", "cloud"), "google-cloud-*": ("Google Cloud", "cloud"),
    "firebase-admin": ("Firebase", "cloud"), "pandas": ("pandas", "data"), "numpy": ("NumPy", "data"), "polars": ("Polars", "data"),
    "scikit-learn": ("scikit-learn", "data"), "torch": ("PyTorch", "data"), "tensorflow": ("TensorFlow", "data"),
    "jax": ("JAX", "data"), "transformers": ("Hugging Face", "ai"), "pyspark": ("Spark", "data"),
    "apache-airflow": ("Airflow", "data"), "dbt-core": ("dbt", "data"), "streamlit": ("Streamlit", "data"),
    "gradio": ("Gradio", "ai"), "opencv-python": ("OpenCV", "data"), "opencv-python-headless": ("OpenCV", "data"),
    "matplotlib": ("Matplotlib", "library"), "openai": ("OpenAI SDK", "ai"), "anthropic": ("Anthropic SDK", "ai"),
    "langchain": ("LangChain", "ai"), "langchain-*": ("LangChain", "ai"), "llama-index": ("LlamaIndex", "ai"),
    "google-genai": ("Gemini SDK", "ai"), "mcp": ("MCP", "ai"), "pytest": ("pytest", "testing"),
    "playwright": ("Playwright", "testing"), "selenium": ("Selenium", "testing"), "hypothesis": ("Hypothesis", "testing"),
    "scrapy": ("Scrapy", "library"), "manim": ("Manim", "library"), "stripe": ("Stripe", "library"),
}
GO = {
    "github.com/gin-gonic/gin": ("Gin", "backend"), "github.com/labstack/echo*": ("Echo", "backend"),
    "github.com/gofiber/fiber*": ("Fiber", "backend"), "github.com/go-chi/chi*": ("chi", "backend"),
    "gorm.io/gorm": ("GORM", "database"), "go.mongodb.org/mongo-driver*": ("MongoDB", "database"),
    "github.com/jackc/pgx*": ("PostgreSQL", "database"), "github.com/lib/pq": ("PostgreSQL", "database"),
    "github.com/redis/go-redis*": ("Redis", "database"), "github.com/aws/aws-sdk-go*": ("AWS", "cloud"),
    "github.com/azure/azure-sdk-for-go*": ("Azure", "cloud"), "cloud.google.com/go*": ("Google Cloud", "cloud"),
    "k8s.io/client-go": ("Kubernetes", "infra"), "google.golang.org/grpc": ("gRPC", "backend"),
    "github.com/spf13/cobra": ("Cobra", "library"), "github.com/stretchr/testify": ("Testify", "testing"),
}
CARGO = {
    "tokio": ("Tokio", "library"), "axum": ("Axum", "backend"), "actix-web": ("Actix Web", "backend"), "rocket": ("Rocket", "backend"),
    "tauri": ("Tauri", "desktop"), "bevy": ("Bevy", "desktop"), "sqlx": ("SQLx", "database"), "diesel": ("Diesel", "database"),
    "leptos": ("Leptos", "frontend"), "yew": ("Yew", "frontend"), "wasm-bindgen": ("WebAssembly", "library"),
}
GEM = {"rails": ("Ruby on Rails", "backend"), "sinatra": ("Sinatra", "backend"), "rspec": ("RSpec", "testing"),
       "rspec-rails": ("RSpec", "testing"), "sidekiq": ("Sidekiq", "library"), "pg": ("PostgreSQL", "database")}
COMPOSER = {"laravel/framework": ("Laravel", "backend"), "symfony/*": ("Symfony", "backend"), "phpunit/phpunit": ("PHPUnit", "testing"),
            "livewire/livewire": ("Livewire", "frontend")}
JVM = {"spring-boot": ("Spring Boot", "backend"), "quarkus": ("Quarkus", "backend"), "micronaut": ("Micronaut", "backend"),
       "ktor": ("Ktor", "backend"), "junit": ("JUnit", "testing"), "hibernate": ("Hibernate", "database"),
       "com.android.application": ("Android", "mobile"), "androidx": ("Android", "mobile"), "jetpack-compose": ("Jetpack Compose", "mobile")}
NUGET = {"microsoft.aspnetcore*": ("ASP.NET Core", "backend"), "microsoft.entityframeworkcore*": ("Entity Framework", "database"),
         "xunit": ("xUnit", "testing"), "nunit": ("NUnit", "testing"), "microsoft.maui*": (".NET MAUI", "mobile")}
PUB = {"flutter": ("Flutter", "mobile"), "flutter_bloc": ("Bloc", "library"), "firebase_core": ("Firebase", "cloud"),
       "riverpod": ("Riverpod", "library"), "flutter_riverpod": ("Riverpod", "library")}
HEX = {"phoenix": ("Phoenix", "backend"), "ecto": ("Ecto", "database"), "phoenix_live_view": ("LiveView", "frontend")}

# a file or folder name that names a technology by itself being there
MARKERS = [
    (re.compile(r"^next\.config\.(js|mjs|ts|cjs)$"), ("Next.js", "frontend")), (re.compile(r"^angular\.json$"), ("Angular", "frontend")),
    (re.compile(r"^nuxt\.config\.\w+$"), ("Nuxt", "frontend")), (re.compile(r"^svelte\.config\.\w+$"), ("SvelteKit", "frontend")),
    (re.compile(r"^astro\.config\.\w+$"), ("Astro", "frontend")), (re.compile(r"^tailwind\.config\.\w+$"), ("Tailwind CSS", "frontend")),
    (re.compile(r"^vite\.config\.\w+$"), ("Vite", "build")), (re.compile(r"^manage\.py$"), ("Django", "backend")),
    (re.compile(r"^dockerfile(\..+)?$", re.I), ("Docker", "infra")), (re.compile(r"^(docker-)?compose\.ya?ml$"), ("Docker Compose", "infra")),
    (re.compile(r"^chart\.yaml$", re.I), ("Helm", "infra")), (re.compile(r"^kustomization\.ya?ml$"), ("Kubernetes", "infra")),
    (re.compile(r"^firebase\.json$"), ("Firebase", "cloud")), (re.compile(r"^vercel\.json$"), ("Vercel", "cloud")),
    (re.compile(r"^netlify\.toml$"), ("Netlify", "cloud")), (re.compile(r"^wrangler\.(toml|jsonc?)$"), ("Cloudflare", "cloud")),
    (re.compile(r"^serverless\.ya?ml$"), ("Serverless", "cloud")), (re.compile(r"^playwright\.config\.\w+$"), ("Playwright", "testing")),
    (re.compile(r"^jest\.config\.\w+$"), ("Jest", "testing")), (re.compile(r"^vitest\.config\.\w+$"), ("Vitest", "testing")),
    (re.compile(r"^(pytest\.ini|conftest\.py)$"), ("pytest", "testing")), (re.compile(r"^cypress\.config\.\w+$"), ("Cypress", "testing")),
    (re.compile(r"^pubspec\.yaml$"), ("Flutter", "mobile")), (re.compile(r"^projectversion\.txt$", re.I), ("Unity", "desktop")),
    (re.compile(r"^\.gitlab-ci\.yml$"), ("GitLab CI", "infra")), (re.compile(r"^azure-pipelines\.ya?ml$"), ("Azure Pipelines", "infra")),
]
TF_PROVIDERS = {"azurerm": ("Azure", "cloud"), "azuread": ("Azure", "cloud"), "aws": ("AWS", "cloud"), "google": ("Google Cloud", "cloud"),
                "kubernetes": ("Kubernetes", "infra"), "helm": ("Helm", "infra"), "cloudflare": ("Cloudflare", "cloud"),
                "vercel": ("Vercel", "cloud"), "digitalocean": ("DigitalOcean", "cloud")}
# first word of a command the agent ran -> tool
TOOLS = {
    "docker": "Docker", "docker-compose": "Docker", "kubectl": "kubectl", "helm": "Helm", "terraform": "Terraform", "az": "Azure CLI",
    "aws": "AWS CLI", "gcloud": "gcloud", "firebase": "Firebase CLI", "vercel": "Vercel CLI", "wrangler": "Wrangler",
    "gh": "GitHub CLI", "git": "git", "pytest": "pytest", "jest": "Jest", "vitest": "Vitest", "playwright": "Playwright",
    "npm": "npm", "pnpm": "pnpm", "yarn": "Yarn", "bun": "Bun", "deno": "Deno", "node": "Node.js", "npx": "npm",
    "uv": "uv", "pip": "pip", "poetry": "Poetry", "python": "Python", "cargo": "Cargo", "go": "Go", "mvn": "Maven",
    "gradle": "Gradle", "dotnet": ".NET CLI", "make": "make", "psql": "psql", "mongosh": "mongosh", "redis-cli": "redis-cli",
    "ffmpeg": "FFmpeg", "curl": "curl", "sops": "SOPS", "ansible": "Ansible", "flutter": "Flutter", "xcodebuild": "Xcode",
    "ruby": "Ruby", "bundle": "Bundler", "rails": "Rails", "php": "PHP", "composer": "Composer", "java": "Java",
}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", "target", "vendor",
             ".terraform", "site-packages", "pods", ".gradle", "out", "coverage", ".idea", ".vscode", ".nuxt", ".svelte-kit",
             "bin", "obj", "library", "temp", "tmp", ".cache", ".turbo", ".pytest_cache", ".mypy_cache", ".tox"}
MAX_DEPTH, MAX_ENTRIES, MAX_FILE = 3, 6000, 2_000_000
# scratch and agent-internal folders: sessions there aren't projects
SKIP_PATHS = ("/appdata/local/temp", "/tmp/", "/scratchpad", "/.claude/", "/.codex/", "/.gemini/", "/.opencode/")
REQ_RX = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
QUOTED_RX = re.compile(r"""["']([A-Za-z0-9][A-Za-z0-9._\-\[\]]*)\s*(?:[<>=!~;\[ ]|["'])""")
TF_RX = re.compile(r"""(?:provider\s+"(\w+)"|source\s*=\s*"[\w.-]+/(\w+)")""")


def match(table: dict, name: str):
    name = name.lower().strip()
    if name in table:
        return table[name]
    for k, v in table.items():
        if k.endswith("*") and name.startswith(k[:-1]):
            return v
    return None


def read(path: str) -> str:
    try:
        if os.path.getsize(path) > MAX_FILE:
            return ""
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def from_file(path: str, name: str) -> set:
    """The technologies one dependency file names, by its dependency names only."""
    low = name.lower()
    found = set()

    def add(table, dep):
        hit = match(table, dep)
        if hit:
            found.add(hit)

    if low == "package.json":
        try:
            data = json.loads(read(path) or "{}")
        except ValueError:
            return found
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            for dep in (data.get(key) or {}) if isinstance(data, dict) else {}:
                add(NPM, dep)
    elif low.startswith("requirements") and low.endswith(".txt"):
        for ln in read(path).splitlines():
            m = REQ_RX.match(ln)
            if m and not ln.lstrip().startswith(("#", "-")):
                add(PYPI, m.group(1).split("[")[0])
    elif low in ("pyproject.toml", "pipfile", "setup.py", "setup.cfg"):
        text = read(path)
        for m in QUOTED_RX.finditer(text):
            add(PYPI, m.group(1).split("[")[0])
        for m in re.finditer(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*=", text, re.M):
            add(PYPI, m.group(1))
    elif low == "go.mod":
        for m in re.finditer(r"^\s*(?:require\s+)?([\w.-]+\.[\w.-]+/[\w./-]+)\s+v", read(path), re.M):
            add(GO, m.group(1))
    elif low == "cargo.toml":
        for m in re.finditer(r"^\s*([A-Za-z0-9_-]+)\s*=", read(path), re.M):
            add(CARGO, m.group(1))
    elif low == "gemfile":
        for m in re.finditer(r"""^\s*gem\s+["']([\w-]+)["']""", read(path), re.M):
            add(GEM, m.group(1))
    elif low == "composer.json":
        try:
            data = json.loads(read(path) or "{}")
        except ValueError:
            return found
        for key in ("require", "require-dev"):
            for dep in (data.get(key) or {}) if isinstance(data, dict) else {}:
                add(COMPOSER, dep)
    elif low in ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
        text = read(path).lower()
        for k, v in JVM.items():
            if k in text:
                found.add(v)
    elif low.endswith(".csproj") or low.endswith(".fsproj"):
        for m in re.finditer(r'PackageReference\s+Include="([\w.]+)"', read(path)):
            add(NUGET, m.group(1))
    elif low == "pubspec.yaml":
        for m in re.finditer(r"^\s{2}([a-z0-9_]+):", read(path), re.M):
            add(PUB, m.group(1))
    elif low == "mix.exs":
        for m in re.finditer(r"\{:(\w+),", read(path)):
            add(HEX, m.group(1))
    elif low.endswith(".tf"):
        for m in TF_RX.finditer(read(path)):
            add(TF_PROVIDERS, m.group(1) or m.group(2))
        found.add(("Terraform", "infra"))
    return found


DEP_FILES = re.compile(r"^(package\.json|requirements.*\.txt|pyproject\.toml|pipfile|setup\.py|setup\.cfg|go\.mod|cargo\.toml|"
                       r"gemfile|composer\.json|pom\.xml|build\.gradle(\.kts)?|settings\.gradle(\.kts)?|.*\.csproj|.*\.fsproj|"
                       r"pubspec\.yaml|mix\.exs|.*\.tf)$", re.I)


def scan_project(root: str) -> dict[str, set]:
    """Technologies by folder (normcased path -> set), down to MAX_DEPTH levels, skipping dependency and build folders."""
    found: dict[str, set] = {}
    seen = 0
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        here = found.setdefault(key(d), set())
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            seen += 1
            if seen > MAX_ENTRIES:
                return {k: v for k, v in found.items() if v}
            name = e.name
            try:
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                low = name.lower()
                if low == ".github" and os.path.isdir(os.path.join(e.path, "workflows")):
                    here.add(("GitHub Actions", "infra"))
                if low in ("k8s", "kubernetes", "manifests"):
                    found.setdefault(key(e.path), set()).add(("Kubernetes", "infra"))
                if depth < MAX_DEPTH and low not in SKIP_DIRS and not name.startswith("."):
                    stack.append((e.path, depth + 1))
                continue
            for rx, tech in MARKERS:
                if rx.match(name.lower()):
                    here.add(tech)
            if DEP_FILES.match(name):
                here |= from_file(e.path, name)
    return {k: v for k, v in found.items() if v}


def techs_of(dirs: dict[str, set]) -> set:
    return set().union(*dirs.values()) if dirs else set()


def key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def project_root(cwd: str) -> str | None:
    """A folder worth reading: it exists and is not the home folder, a drive root or a temp folder."""
    if not cwd:
        return None
    path = os.path.normpath(cwd)
    home = os.path.normpath(os.path.expanduser("~"))
    if not os.path.isdir(path) or path == home or os.path.dirname(path) == path or path == os.path.dirname(home):
        return None
    low = path.replace("\\", "/").lower()
    if any(x in low for x in SKIP_PATHS):
        return None
    return path


SPLIT_RX = re.compile(r"&&|\|\||;|\|")
ASSIGN_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SKIP_FIRST = {"cd", "export", "set", "source", ".", "pushd", "popd", "sleep", "echo", "true", "env", "sudo", "time", "nohup"}
ALIASES = {"python3": "python", "py": "python", "pip3": "pip"}


def tool_of(cmd: str | None) -> str | None:
    """The known tool a shell command runs, skipping `cd x &&`, env assignments and paths."""
    for seg in SPLIT_RX.split(cmd or ""):
        words = [w for w in seg.split() if not ASSIGN_RX.match(w)]
        if not words:
            continue
        w = re.split(r"[\\/]", words[0].strip("\"'`()"))[-1].lower()
        w = re.sub(r"\.(exe|cmd|bat)$", "", w)
        if not w or w in SKIP_FIRST:
            continue
        return TOOLS.get(ALIASES.get(w, w))
    return None


def by_edits(edits: list[tuple[str, str]], scans: dict[str, dict]) -> tuple[Counter, int]:
    """Edits made under a folder whose dependency files name a technology: a backend edit never counts for the frontend."""
    hits, total = Counter(), 0
    for cwd, f in edits:
        root = project_root(cwd)
        if root not in scans:
            continue
        path, top_dir = key(os.path.join(cwd, f)), key(root)
        if not path.startswith(top_dir + os.sep):
            continue
        total += 1
        found, d = set(), os.path.dirname(path)
        while True:
            found |= scans[root].get(d, set())
            if d == top_dir or len(d) <= len(top_dir):
                break
            d = os.path.dirname(d)
        hits.update({name for name, _ in found})
    return hits, total


def build(sessions: list[dict]) -> dict:
    """A technology's share is its share of the agents' file edits; with no edits logged, of the prompts typed in projects that use it."""
    prompts, lines, runs, edits = Counter(), Counter(), Counter(), []
    for s in sessions:
        cwd = s.get("cwd") or ""
        prompts[cwd] += len(prompts_of(s))
        for ev in s["events"]:
            if is_edit(ev):
                files = [f for f in ev.get("files") or [ev.get("file")] if f]
                edits += [(cwd, f) for f in files]
                lang = language_of(files[0]) if files else None
                if lang and lang != "other" and lang not in NOT_PROGRAMMING:
                    lines[lang] += ev.get("add") or 0
            if ev.get("k") == "tool" and ev.get("name") in SHELL_TOOLS and not ev.get("sub"):
                tool = tool_of(ev.get("cmd"))
                if tool:
                    runs[tool] += 1
    roots: Counter = Counter()
    for cwd, n in prompts.items():
        root = project_root(cwd)
        if root:
            roots[root] += n
    scans = {root: scan_project(root) for root in roots}
    hits, total = by_edits(edits, scans)
    basis = "edits"
    if not total:
        basis, total = "prompts", sum(roots.values())
        for root, n in roots.items():
            hits.update({name: n for name, _ in techs_of(scans[root])})
    kinds = {name: kind for dirs in scans.values() for name, kind in techs_of(dirs)}
    n_lines = sum(lines.values())
    return {"languages": [{"name": ALLOW["languages"][k]["label"], "share": v / n_lines} for k, v in lines.most_common(8) if v],
            "technologies": [{"name": k, "share": v / total} for k, v in hits.most_common() if v and kinds.get(k) != "build"][:16],
            "share_basis": basis, "tools": [{"name": k, "runs": v} for k, v in runs.most_common(10)]}
