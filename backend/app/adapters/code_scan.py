"""Code scanner: finds LLM/agent SDK usage in a repository ("shadow AI") and normalises it into one system record.
Works on a local directory or a GitHub repo (read-only REST API, with rate-limit handling and retries).
Never stores source code: only import lines as evidence, plus counts."""
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator

import httpx

from app.adapters.base import SOURCE_LABELS  # noqa: F401  (re-exported for callers)
from app.agents.schemas import AISystemRecord, Evidence
from app.docs.redact import PATTERNS, Redactor
from app.observability.logging import log
from app.observability.trace import traced

# canonical provider -> (vendor label, python modules / pip names, js packages)
PROVIDERS: dict[str, dict] = {
    "openai": {"vendor": "OpenAI", "py": ["openai"], "js": ["openai"]},
    "anthropic": {"vendor": "Anthropic", "py": ["anthropic"], "js": ["@anthropic-ai/sdk"]},
    "google": {"vendor": "Google", "py": ["google.generativeai", "google.genai", "vertexai", "google-generativeai",
                                         "google-genai"], "js": ["@google/generative-ai", "@google/genai"]},
    "mistral": {"vendor": "Mistral", "py": ["mistralai"], "js": ["@mistralai/mistralai"]},
    "cohere": {"vendor": "Cohere", "py": ["cohere"], "js": ["cohere-ai"]},
    "aws": {"vendor": "AWS Bedrock", "py": ["bedrock-runtime", "langchain_aws"], "js": ["@aws-sdk/client-bedrock-runtime"]},
}
FRAMEWORKS: dict[str, dict] = {
    "langchain": {"py": ["langchain", "langchain_core", "langchain_openai", "langchain_anthropic"], "js": ["langchain", "@langchain/core"]},
    "langgraph": {"py": ["langgraph"], "js": ["@langchain/langgraph"]},
    "crewai": {"py": ["crewai"], "js": []},
    "llamaindex": {"py": ["llama_index", "llama-index"], "js": ["llamaindex"]},
    "litellm": {"py": ["litellm"], "js": []},
    "autogen": {"py": ["autogen", "pyautogen"], "js": []},
    "vercel-ai-sdk": {"py": [], "js": ["ai", "@ai-sdk/openai", "@ai-sdk/anthropic"]},
    "transformers": {"py": ["transformers"], "js": ["@huggingface/transformers"]},
}
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".ipynb"}
DEP_FILES = {"requirements.txt", "pyproject.toml", "package.json", "Pipfile", "setup.py"}
SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "dist", "build", "__pycache__", ".next", "site-packages"}
MAX_FILES, MAX_BYTES = 400, 200_000

MODEL_RE = re.compile(r"""["'`]((?:gpt-|o[134]-|claude-|gemini-|llama|mistral-|mixtral|nemotron|command-)[\w.\-:/]*)["'`]""", re.I)
PY_IMPORT = re.compile(r"^\s*(?:import|from)\s+([\w.]+)", re.M)
JS_IMPORT = re.compile(r"""(?:from\s+|require\(\s*|import\s+)["']([^"']+)["']""")
SECRET_RE = next(p for kind, p, _ in PATTERNS if kind == "SECRET")


@dataclass
class Hit:
    kind: str            # provider | framework
    name: str
    path: str
    line: int
    text: str


@dataclass
class ScanResult:
    repo: str
    hits: list[Hit] = field(default_factory=list)
    models: set = field(default_factory=set)
    secrets: list[tuple[str, int]] = field(default_factory=list)      # (path, line): NEVER the value
    files: int = 0
    readme: str = ""
    owner: str | None = None
    errors: list[str] = field(default_factory=list)


def _match(module: str, names: Iterable[str]) -> bool:
    return any(module == n or module.startswith(n + ".") or module.startswith(n + "/") for n in names)


def _classify(module: str, lang: str):
    for prov, d in PROVIDERS.items():
        if _match(module, d[lang]):
            return "provider", prov
    for fw, d in FRAMEWORKS.items():
        if _match(module, d[lang]):
            return "framework", fw
    return None


def scan_file(res: ScanResult, path: str, text: str) -> None:
    name = path.rsplit("/", 1)[-1]
    res.files += 1
    if name == "package.json":
        try:
            pkg = json.loads(text)
        except json.JSONDecodeError:
            return
        for sect in ("dependencies", "devDependencies"):
            for dep in (pkg.get(sect) or {}):
                c = _classify(dep, "js")
                if c:
                    res.hits.append(Hit(*c, path, 0, f'"{dep}" in package.json'))
        if not res.owner and isinstance(pkg.get("author"), (str, dict)):
            a = pkg["author"]
            res.owner = (a if isinstance(a, str) else a.get("name") or "").split("<")[0].strip() or None
        return
    if name.lower().startswith("requirements") or name in ("pyproject.toml", "Pipfile", "setup.py"):
        for i, line in enumerate(text.splitlines(), 1):
            pkg = re.split(r"[=<>~!\[\s;#]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")
            for cand in (pkg, pkg.replace("-", ".")):
                c = _classify(cand, "py")
                if c:
                    res.hits.append(Hit(*c, path, i, line.strip()[:120]))
                    break
        return
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in CODE_EXT:
        return
    if ext == ".ipynb":
        try:
            text = "\n".join("".join(c.get("source", [])) for c in json.loads(text).get("cells", [])
                             if c.get("cell_type") == "code")
        except json.JSONDecodeError:
            return
    lines = text.splitlines()
    if ext in (".py", ".ipynb"):
        for m in PY_IMPORT.finditer(text):
            c = _classify(m.group(1), "py")
            if c:
                ln = text.count("\n", 0, m.start()) + 1
                res.hits.append(Hit(*c, path, ln, lines[ln - 1].strip()[:120]))
    else:
        for i, line in enumerate(lines, 1):
            for m in JS_IMPORT.finditer(line):
                c = _classify(m.group(1), "js")
                if c:
                    res.hits.append(Hit(*c, path, i, line.strip()[:120]))
    for m in MODEL_RE.finditer(text):
        res.models.add(m.group(1))
    for i, line in enumerate(lines, 1):
        if SECRET_RE.search(line):
            res.secrets.append((path, i))


def scan_meta(res: ScanResult, path: str, text: str) -> None:
    low = path.lower()
    if low.endswith("readme.md") and not res.readme:
        for line in text.splitlines():
            s = line.strip()
            if s and not s.startswith(("#", "!", "[", "<", "```", "---")):
                res.readme = s[:200]
                break
    if low.endswith("codeowners") and not res.owner:
        for line in text.splitlines():
            parts = line.split("#")[0].split()
            if len(parts) >= 2:
                res.owner = parts[1].lstrip("@")
                break


# ---------------------------------------------------------------- sources of files

def local_files(root: Path) -> Iterator[tuple[str, str]]:
    n = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.stat().st_size > MAX_BYTES:
            continue
        if p.suffix not in CODE_EXT and p.name not in DEP_FILES and not p.name.lower().startswith(("requirements", "readme", "codeowners")):
            continue
        if (n := n + 1) > MAX_FILES:
            return
        try:
            yield p.relative_to(root).as_posix(), p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue


class GitHubClient:
    """Read-only GitHub REST client: honours rate limits (Retry-After / x-ratelimit-reset), retries 5xx with backoff.
    Use a fine-grained, read-only token (Contents: read) so the platform never holds more access than it needs."""
    BASE = "https://api.github.com"

    def __init__(self, token: str | None = None, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, max_wait: float = 30.0):
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "truvan-scanner"}
        if token:
            h["Authorization"] = f"Bearer {token}"
        self.http = httpx.Client(base_url=self.BASE, headers=h, transport=transport, timeout=30)
        self.sleep, self.max_wait, self.retries = sleep, max_wait, 0

    def get(self, url: str, raw: bool = False, attempts: int = 4) -> httpx.Response:
        headers = {"Accept": "application/vnd.github.raw+json"} if raw else {}
        delay = 1.0
        for i in range(attempts):
            r = self.http.get(url, headers=headers)
            limited = r.status_code == 429 or (r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0")
            if limited or r.status_code >= 500:
                if i == attempts - 1:
                    return r
                wait = delay
                if "retry-after" in r.headers:
                    wait = float(r.headers["retry-after"])
                elif limited and "x-ratelimit-reset" in r.headers:
                    wait = max(0.0, float(r.headers["x-ratelimit-reset"]) - time.time())
                wait = min(wait, self.max_wait)
                self.retries += 1
                log.warning("github_retry", status=r.status_code, wait=round(wait, 1), attempt=i + 1)
                self.sleep(wait)
                delay *= 2
                continue
            return r
        return r  # pragma: no cover

    def files(self, repo: str, ref: str | None, res: ScanResult) -> Iterator[tuple[str, str]]:
        info = self.get(f"/repos/{repo}")
        if info.status_code != 200:
            res.errors.append(f"repo lookup failed: HTTP {info.status_code}")
            return
        ref = ref or info.json().get("default_branch", "main")
        tree = self.get(f"/repos/{repo}/git/trees/{ref}?recursive=1")
        if tree.status_code != 200:
            res.errors.append(f"tree fetch failed: HTTP {tree.status_code}")
            return
        items = [t for t in tree.json().get("tree", []) if t.get("type") == "blob"
                 and not any(part in SKIP_DIRS for part in t["path"].split("/")) and t.get("size", 0) <= MAX_BYTES]
        wanted = [t for t in items if t["path"].rsplit("/", 1)[-1] in DEP_FILES
                  or t["path"].rsplit("/", 1)[-1].lower().startswith(("requirements", "readme", "codeowners"))]
        wanted += [t for t in items if "." + t["path"].rsplit(".", 1)[-1] in CODE_EXT and t not in wanted]
        for t in wanted[:MAX_FILES]:                     # dependency files first, then source
            r = self.get(f"/repos/{repo}/contents/{t['path']}?ref={ref}", raw=True)
            if r.status_code == 200:
                yield t["path"], r.text
            else:
                res.errors.append(f"{t['path']}: HTTP {r.status_code}")


# ---------------------------------------------------------------- normalisation

def _humanise(repo_name: str) -> str:
    return " ".join(w.capitalize() for w in re.split(r"[-_\s]+", repo_name) if w)


def to_record(res: ScanResult, repo_label: str) -> AISystemRecord | None:
    if not res.hits:
        return None                                       # no LLM usage: not an AI system, no record
    red = Redactor()
    providers = sorted({h.name for h in res.hits if h.kind == "provider"})
    frameworks = sorted({h.name for h in res.hits if h.kind == "framework"})
    first = min(res.hits, key=lambda h: (h.kind != "provider", h.path, h.line))
    vendors = ", ".join(PROVIDERS[p]["vendor"] for p in providers)
    rec = AISystemRecord(
        name=_humanise(repo_label.rsplit("/", 1)[-1]),
        owner=res.owner, purpose=res.readme or None, vendor=vendors or None, method="rule",
        confidence=0.9 if providers else 0.7,
        extras={"providers": ",".join(providers), "frameworks": ",".join(frameworks),
                "models": ",".join(sorted(res.models)[:10]), "files_scanned": str(res.files),
                "repo": repo_label, "hits": str(len(res.hits)), "secrets_suspected": str(len(res.secrets))},
    )
    rec.evidence = Evidence(ref=f"{first.path}:{first.line}" if first.line else first.path,
                            quote=red.text(first.text), verified=True)
    if res.secrets:
        p, ln = res.secrets[0]
        rec.flags.append("hardcoded_secret_suspected")
        rec.extras["secret_location"] = f"{p}:{ln}"        # location only, never the value
    return rec


class CodeScanAdapter:
    name, source = "code-scan", "code"

    def __init__(self, kind: str, target: str, *, root: Path | None = None, ref: str | None = None,
                 token: str | None = None, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self.kind, self.target, self.root, self.ref = kind, target, root, ref
        self.gh = GitHubClient(token, transport, sleep) if kind == "github" else None

    @traced("adapter.code_scan", "tool", capture=False)
    def scan(self) -> tuple[list[AISystemRecord], dict]:
        res = ScanResult(repo=self.target)
        files = local_files(self.root) if self.kind == "local" else self.gh.files(self.target, self.ref, res)
        for path, text in files:
            scan_file(res, path, text)
            scan_meta(res, path, text)
        rec = to_record(res, self.target)
        stats = {"repo": self.target, "files_scanned": res.files, "ai_usage_found": rec is not None,
                 "providers": sorted({h.name for h in res.hits if h.kind == "provider"}),
                 "frameworks": sorted({h.name for h in res.hits if h.kind == "framework"}),
                 "secrets_suspected": len(res.secrets), "errors": res.errors,
                 "rate_limit_retries": self.gh.retries if self.gh else 0}
        log.info("code_scan_done", **{k: v for k, v in stats.items() if k != "errors"}, errors=len(res.errors))
        return ([rec] if rec else []), stats
