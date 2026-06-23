"""Turn an uploaded project zip into a structured, LLM-ready manifest.

The extractor walks a zip archive, throws away the noise (dependencies, build
output, binaries), classifies what's left, and picks a small, representative
set of files to show the agent — along with a single `processed_content` string
that bundles the file tree and those file contents with clear delimiters.
"""

import asyncio
import zipfile
from typing import Any

from pydantic import BaseModel

# --- Tuning constants -------------------------------------------------------

ONE_MB = 1024 * 1024

# Don't dump an entire huge file into the LLM prompt; cap each selected file.
MAX_FILE_CONTENT_CHARS = 20_000

# At most this many code files are sampled from each top-level directory.
MAX_CODE_SAMPLES_PER_DIR = 3

# Directory names that are almost always noise (any path containing them is skipped).
EXCLUDED_DIRS = {
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "dist",
    "build",
    ".next",
}

# Lockfiles are huge and add no signal for the agent.
EXCLUDED_LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
}

# Binary/media file extensions we never want to read.
EXCLUDED_EXTENSIONS = {
    ".pyc",
    # images
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".ico", ".webp",
    # videos
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
}

# A human-readable list of everything we filter out, surfaced in the manifest.
EXCLUDED_PATTERNS = [
    "node_modules/",
    ".git/",
    "__pycache__/",
    ".venv/",
    "*.pyc",
    "dist/",
    "build/",
    ".next/",
    "images",
    "videos",
    "lockfiles",
    "binary files larger than 1MB",
]

# Extension -> category. Anything not listed falls into "other".
DOC_EXTENSIONS = {".md", ".rst", ".txt", ".adoc"}
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".rb", ".rs",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".php", ".swift", ".kt", ".scala",
    ".sh", ".sql",
}
CONFIG_EXTENSIONS = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".env", ".xml"}

# Filenames that are config regardless of (or lacking) an extension.
CONFIG_FILENAMES = {"dockerfile", "makefile", "requirements.txt", ".gitignore"}

# Top-level dependency manifests we always want to show the agent.
DEPENDENCY_MANIFESTS = {"package.json", "pyproject.toml", "requirements.txt"}


class ProjectManifest(BaseModel):
    """A structured summary of an uploaded project."""

    file_tree: dict[str, Any]
    file_categories: dict[str, int]
    selected_files: list[tuple[str, str]]
    excluded_patterns: list[str]
    total_files: int
    total_size_bytes: int
    processed_content: str


# --- Small, single-purpose helpers ------------------------------------------


def _get_extension(filename: str) -> str:
    """Return the lowercased extension (including the dot), or '' if none."""
    dot_index = filename.rfind(".")
    if dot_index == -1:
        return ""
    return filename[dot_index:].lower()


def _categorize(path: str) -> str:
    """Classify a file path as 'docs', 'code', 'config', or 'other'."""
    filename = path.split("/")[-1].lower()
    if filename in CONFIG_FILENAMES:
        return "config"

    extension = _get_extension(filename)
    if extension in DOC_EXTENSIONS:
        return "docs"
    if extension in CODE_EXTENSIONS:
        return "code"
    if extension in CONFIG_EXTENSIONS:
        return "config"
    return "other"


def _should_exclude(path: str, size: int) -> bool:
    """Decide whether a file should be dropped from the manifest."""
    path_segments = path.split("/")

    # Drop anything living inside a known noise directory.
    if any(segment in EXCLUDED_DIRS for segment in path_segments):
        return True

    filename = path_segments[-1]
    if filename in EXCLUDED_LOCKFILES:
        return True

    if _get_extension(filename) in EXCLUDED_EXTENSIONS:
        return True

    # Large "other" files are almost always binaries we can't read usefully.
    if size > ONE_MB and _categorize(path) == "other":
        return True

    return False


def _build_file_tree(paths: list[str]) -> dict[str, Any]:
    """Build a nested dict directory structure from flat file paths.

    Files are stored as leaves with a value of None; directories are nested
    dicts. Example: ["src/app.py"] -> {"src": {"app.py": None}}.
    """
    tree: dict[str, Any] = {}
    for path in paths:
        segments = path.split("/")
        current_level = tree
        # Walk/create the directory nodes leading up to the file.
        for directory in segments[:-1]:
            current_level = current_level.setdefault(directory, {})
        # The final segment is the file itself.
        current_level[segments[-1]] = None
    return tree


def _render_file_tree(tree: dict[str, Any], indent: str = "") -> list[str]:
    """Render the nested file tree into sorted, indented text lines."""
    lines = []
    for name in sorted(tree):
        child = tree[name]
        if child is None:
            # Leaf node = a file.
            lines.append(f"{indent}{name}")
        else:
            # Nested dict = a directory; recurse one level deeper.
            lines.append(f"{indent}{name}/")
            lines.extend(_render_file_tree(child, indent + "  "))
    return lines


def _count_categories(paths: list[str]) -> dict[str, int]:
    """Count how many files fall into each category."""
    counts = {"docs": 0, "code": 0, "config": 0, "other": 0}
    for path in paths:
        counts[_categorize(path)] += 1
    return counts


def _is_top_level(path: str) -> bool:
    """Return True if the file sits in the project root (no parent directory)."""
    return "/" not in path


def _select_file_paths(paths: list[str]) -> list[str]:
    """Pick the most useful files to feed the agent, without duplicates.

    Selection priority:
      1. Top-level README.md
      2. Other top-level docs
      3. Dependency manifests (package.json, pyproject.toml, requirements.txt)
      4. Up to 3 representative code files per top-level directory
    """
    selected = []
    already_added = set()

    def add(path: str) -> None:
        if path not in already_added:
            already_added.add(path)
            selected.append(path)

    # 1. Top-level README (case-insensitive).
    for path in paths:
        if _is_top_level(path) and path.lower() == "readme.md":
            add(path)

    # 2. Remaining top-level documentation files.
    for path in paths:
        if _is_top_level(path) and _categorize(path) == "docs":
            add(path)

    # 3. Dependency manifests at the project root.
    for path in paths:
        if _is_top_level(path) and path.lower() in DEPENDENCY_MANIFESTS:
            add(path)

    # 4. A few code samples from each top-level directory.
    code_by_directory: dict[str, list[str]] = {}
    for path in paths:
        if _categorize(path) == "code":
            top_level = path.split("/")[0] if "/" in path else "."
            code_by_directory.setdefault(top_level, []).append(path)

    for code_paths in code_by_directory.values():
        for path in sorted(code_paths)[:MAX_CODE_SAMPLES_PER_DIR]:
            add(path)

    return selected


def _read_text(archive: zipfile.ZipFile, path: str) -> str:
    """Read a file from the archive as text, replacing undecodable bytes."""
    raw_bytes = archive.read(path)
    text = raw_bytes.decode("utf-8", errors="replace")
    if len(text) > MAX_FILE_CONTENT_CHARS:
        return text[:MAX_FILE_CONTENT_CHARS] + "\n... [truncated]"
    return text


def _build_processed_content(tree_text: str, selected_files: list[tuple[str, str]]) -> str:
    """Assemble the single LLM-ready string from the tree and selected files."""
    sections = ["# Project structure", tree_text, ""]
    for path, content in selected_files:
        sections.append(f"# File: {path}")
        sections.append(content)
        sections.append("")  # blank line as a delimiter between files
    return "\n".join(sections)


# --- The service ------------------------------------------------------------


class ProjectExtractor:
    """Extracts a structured manifest from an uploaded project zip."""

    async def extract(
        self,
        zip_path: str,
        max_files: int = 2000,
        max_size_mb: int = 50,
    ) -> ProjectManifest:
        """Extract a manifest from a zip file.

        Args:
            zip_path: Path to the zip file on disk.
            max_files: Reject the project if it has more files than this.
            max_size_mb: Reject the project if its content exceeds this size.

        Returns:
            A ProjectManifest describing the project.

        Raises:
            ValueError: If the project exceeds the file count or size limits.
            zipfile.BadZipFile: If the file isn't a valid zip archive.
        """
        # zipfile is synchronous and CPU/IO-bound, so run it off the event loop.
        return await asyncio.to_thread(
            self._extract_sync, zip_path, max_files, max_size_mb
        )

    def _extract_sync(
        self, zip_path: str, max_files: int, max_size_mb: int
    ) -> ProjectManifest:
        """The blocking extraction work, run in a worker thread."""
        with zipfile.ZipFile(zip_path) as archive:
            # Keep only real files we care about (skip directories + excluded ones).
            included_files = []  # list of (path, size)
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if _should_exclude(info.filename, info.file_size):
                    continue
                included_files.append((info.filename, info.file_size))

            total_files = len(included_files)
            total_size_bytes = sum(size for _, size in included_files)

            # Fail loudly (and helpfully) if the project is too big to handle.
            if total_files > max_files:
                raise ValueError(
                    f"Project has {total_files} files, which exceeds the limit "
                    f"of {max_files}. Exclude dependencies and generated files "
                    f"(e.g. node_modules, .venv, build/, dist/) and try again."
                )
            size_limit_bytes = max_size_mb * ONE_MB
            if total_size_bytes > size_limit_bytes:
                actual_mb = total_size_bytes / ONE_MB
                raise ValueError(
                    f"Project content is {actual_mb:.1f} MB, which exceeds the "
                    f"limit of {max_size_mb} MB. Exclude large binaries, "
                    f"datasets, media files, or vendored dependencies."
                )

            included_paths = [path for path, _ in included_files]

            file_tree = _build_file_tree(included_paths)
            tree_text = "\n".join(_render_file_tree(file_tree))

            # Read the contents of just the files we chose to show the agent.
            selected_files = [
                (path, _read_text(archive, path))
                for path in _select_file_paths(included_paths)
            ]

            return ProjectManifest(
                file_tree=file_tree,
                file_categories=_count_categories(included_paths),
                selected_files=selected_files,
                excluded_patterns=EXCLUDED_PATTERNS,
                total_files=total_files,
                total_size_bytes=total_size_bytes,
                processed_content=_build_processed_content(tree_text, selected_files),
            )


# Module-level singleton — the extractor is stateless and cheap to share.
project_extractor = ProjectExtractor()
