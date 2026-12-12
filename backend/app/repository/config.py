"""Windows-safe repository workspace and storage paths."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
WORKSPACES = ROOT / "workspaces"
INDEX_ROOT = ROOT / "data" / "vectors" / "repository"
CHROMA_ROOT = ROOT / "data" / "vectors" / "chroma"
NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$")

# No filesystem edits or shell execution are exposed by Stage 4.
SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", ".next", "dist",
    "build", "out", "target", "coverage", "__pycache__", ".idea",
    ".vscode", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".tox", ".cache", ".turbo", "vendor", "site-packages",
}
SKIP_NAMES = {
    ".env", ".npmrc", ".pypirc", "id_rsa", "id_ed25519", "credentials.json",
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock",
    "uv.lock", "cargo.lock", "composer.lock", "go.sum",
}
SKIP_EXT = {".pem", ".key", ".p12", ".pfx", ".db", ".sqlite", ".sqlite3", ".zip", ".gz", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".woff", ".woff2", ".exe", ".dll", ".so", ".bin", ".pyc", ".class", ".jar", ".mp4", ".mp3", ".csv", ".ipynb"}
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".h", ".cpp", ".cs", ".html", ".css", ".scss", ".sql", ".sh", ".ps1", ".rb", ".php", ".kt", ".swift", ".md", ".json", ".yaml", ".yml", ".toml", ".xml", ".txt"}
MAX_FILES = 600
MAX_BYTES = 12 * 1024 * 1024
MAX_FILE_BYTES = 128 * 1024
MAX_CHUNKS = 2200


def valid_project_name(name: str) -> bool:
    return bool(NAME_PATTERN.fullmatch(name)) and name not in {".", ".."}


def is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def project_path(name: str) -> Path:
    if not valid_project_name(name):
        raise ValueError("Project name must be a simple folder name (no slashes).")
    base = WORKSPACES.resolve()
    candidate = WORKSPACES / name
    if not candidate.is_dir() or is_link(candidate) or not candidate.resolve().is_relative_to(base):
        raise ValueError("Project folder not found inside D:\\LocalCodingAI\\workspaces.")
    return candidate.resolve()


def allowed_file(name: str) -> bool:
    lower = name.lower()
    return (not lower.startswith(".env") and lower not in SKIP_NAMES
            and not any(word in lower for word in ("secret", "token", "password", "credential"))
            and Path(lower).suffix not in SKIP_EXT
            and (Path(lower).suffix in CODE_EXT or lower in {"dockerfile", "makefile", "readme", "license"}))
