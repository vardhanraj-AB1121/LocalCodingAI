"""Security limits and workspace path validation for local-only file tools."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
WORKSPACES = ROOT / "workspaces"
BACKUP_ROOT = ROOT / "data" / "file_backups"

MAX_FILE_BYTES = 256 * 1024
MAX_ENTRIES = 250
MAX_DEPTH = 16
PREVIEW_TTL_SECONDS = 600
MAX_PENDING = 64

PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
INVALID_CHARS = set('<>:"\\|?*')
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
BLOCKED_PARTS = {
    ".git", ".venv", "venv", "env", "node_modules", ".next", "dist", "build",
    "out", "coverage", "target", "vendor", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".turbo", ".cache", ".idea", ".vscode",
    "site-packages", "data", ".secrets",
}
BLOCKED_NAMES = {
    ".env", ".npmrc", ".pypirc", "id_rsa", "id_ed25519", "credentials.json",
    "secrets.json", "secrets.yaml", "secrets.yml", "token.json", "token.txt",
}
CODE_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".java", ".go", ".rs", ".c", ".h", ".cpp", ".cc", ".hpp",
    ".cs", ".html", ".css", ".scss", ".sql", ".sh", ".ps1",
    ".rb", ".php", ".kt", ".swift", ".md", ".json", ".yaml",
    ".yml", ".toml", ".xml", ".txt", ".ini", ".cfg", ".properties",
    ".gradle", ".vue", ".svelte", ".ipynb",
}
SPECIAL_TEXT_FILES = {"dockerfile", "makefile", "readme", "license", "procfile"}


class FileToolError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def is_link(path: Path) -> bool:
    """Reject symbolic links and Windows directory junctions (Python 3.12+)."""
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def safe_component(name: str, *, directory: bool = False) -> None:
    if (not name or name in {".", ".."} or name.startswith(".")
            or name.endswith(" ") or name.endswith(".")
            or any(c in INVALID_CHARS or ord(c) < 32 for c in name)
            or name.upper().split(".")[0] in RESERVED
            or name.lower() in BLOCKED_PARTS
            or name.lower() in BLOCKED_NAMES
            or name.lower().startswith(".env")
            or any(word in name.lower() for word in ("secret", "password", "credential", "private_key"))):
        raise FileToolError(f"Protected or invalid path component: {name!r}")
    if not directory:
        lower = name.lower()
        if Path(lower).suffix not in CODE_EXTENSIONS and lower not in SPECIAL_TEXT_FILES:
            raise FileToolError("Only recognized source/text files may be opened or edited")


def project_root(project: str) -> Path:
    if not PROJECT_RE.fullmatch(project) or project in {".", ".."}:
        raise FileToolError("Invalid project name")
    safe_component(project, directory=True)
    if is_link(WORKSPACES):
        raise FileToolError("Workspaces root cannot be a link")
    root = WORKSPACES.resolve()
    candidate = WORKSPACES / project
    if not candidate.is_dir() or is_link(candidate):
        raise FileToolError("Project not found", 404)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise FileToolError("Project is outside workspaces")
    return resolved


def safe_path(project: str, relative: str, *, directory: bool = False) -> Path:
    root = project_root(project)
    if not isinstance(relative, str) or not relative or len(relative) > 350:
        raise FileToolError("A short project-relative path is required")
    if relative.startswith("/") or "\\" in relative:
        raise FileToolError("Use project-relative paths with forward slashes")
    segments = relative.split("/")
    if len(segments) > MAX_DEPTH or any(not segment for segment in segments):
        raise FileToolError("Invalid or excessively deep path")
    for pos, segment in enumerate(segments):
        safe_component(segment, directory=directory or pos < len(segments) - 1)
    current = root
    for segment in segments:
        current = current / segment
        if is_link(current):
            raise FileToolError("Symbolic links and junctions are not accessible")
    if not current.resolve().is_relative_to(root):
        raise FileToolError("Path escapes the selected project")
    return current


def directory_path(project: str, relative: str = "") -> Path:
    path = project_root(project) if not relative else safe_path(project, relative, directory=True)
    if not path.is_dir():
        raise FileToolError("Directory not found", 404)
    return path
