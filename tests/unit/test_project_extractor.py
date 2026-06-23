"""Unit tests for ProjectExtractor, using small zip fixtures built on the fly."""

import zipfile

import pytest

from app.services.project_extractor import ProjectExtractor


def _make_zip(path, files: dict[str, bytes]) -> str:
    """Write a zip at `path` containing the given {name: bytes} files."""
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return str(path)


def _sample_project(tmp_path) -> str:
    """Build a representative project zip with noise and excluded files."""
    files = {
        "README.md": b"# My Project\nDoes things.",
        "package.json": b'{"name": "my-project"}',
        "src/app.py": b"print('app')",
        "src/util.py": b"print('util')",
        # 4th and 5th code files exist so we can check the 3-per-dir cap.
        "src/extra1.py": b"print('extra1')",
        "src/extra2.py": b"print('extra2')",
        "docs/guide.md": b"# Guide",
        # --- everything below should be excluded ---
        "node_modules/lib.js": b"noise",
        ".git/config": b"noise",
        "__pycache__/app.cpython-311.pyc": b"noise",
        "logo.png": b"binaryimage",
        "package-lock.json": b"{}",
    }
    return _make_zip(tmp_path / "project.zip", files)


async def test_excludes_noise_directories_and_files(tmp_path):
    extractor = ProjectExtractor()
    manifest = await extractor.extract(_sample_project(tmp_path))

    # 6 real files remain: README, package.json, 4 code files, guide.md = 7.
    # (README, package.json, src/app, src/util, src/extra1, src/extra2, docs/guide)
    assert manifest.total_files == 7

    selected_paths = [path for path, _ in manifest.selected_files]
    assert "node_modules/lib.js" not in selected_paths
    assert "logo.png" not in selected_paths
    assert "package-lock.json" not in selected_paths
    assert "__pycache__/app.cpython-311.pyc" not in selected_paths


async def test_categorizes_files(tmp_path):
    extractor = ProjectExtractor()
    manifest = await extractor.extract(_sample_project(tmp_path))

    # README.md + docs/guide.md = 2 docs; package.json = 1 config; 4 code files.
    assert manifest.file_categories["docs"] == 2
    assert manifest.file_categories["config"] == 1
    assert manifest.file_categories["code"] == 4
    assert manifest.file_categories["other"] == 0


async def test_selects_key_files_and_caps_code_samples(tmp_path):
    extractor = ProjectExtractor()
    manifest = await extractor.extract(_sample_project(tmp_path))

    selected_paths = [path for path, _ in manifest.selected_files]
    assert "README.md" in selected_paths
    assert "package.json" in selected_paths
    # Only *top-level* docs are selected, so a nested doc is not fed to the agent.
    assert "docs/guide.md" not in selected_paths

    # Only 3 of the 4 code files under src/ should be sampled.
    src_code_selected = [p for p in selected_paths if p.startswith("src/")]
    assert len(src_code_selected) == 3


async def test_processed_content_has_tree_and_file_delimiters(tmp_path):
    extractor = ProjectExtractor()
    manifest = await extractor.extract(_sample_project(tmp_path))

    content = manifest.processed_content
    assert "# Project structure" in content
    assert "# File: README.md" in content
    assert "Does things." in content  # actual README body is included


async def test_file_tree_is_nested(tmp_path):
    extractor = ProjectExtractor()
    manifest = await extractor.extract(_sample_project(tmp_path))

    # src/ should be a nested dict, app.py a leaf (None).
    assert isinstance(manifest.file_tree["src"], dict)
    assert manifest.file_tree["src"]["app.py"] is None
    assert manifest.file_tree["README.md"] is None


async def test_raises_when_too_many_files(tmp_path):
    extractor = ProjectExtractor()
    zip_path = _sample_project(tmp_path)

    with pytest.raises(ValueError, match="exceeds the limit"):
        await extractor.extract(zip_path, max_files=2)


async def test_raises_when_too_large(tmp_path):
    # One readable text file just over 1 MB (stays included, trips the size cap).
    big_text = b"a" * (2 * 1024 * 1024)
    zip_path = _make_zip(tmp_path / "big.zip", {"src/big.py": big_text})

    extractor = ProjectExtractor()
    with pytest.raises(ValueError, match="exceeds the limit"):
        await extractor.extract(zip_path, max_size_mb=1)


async def test_large_binary_is_excluded(tmp_path):
    # A >1MB "other" file (no known text extension) should be filtered out.
    big_binary = b"\x00" * (2 * 1024 * 1024)
    zip_path = _make_zip(
        tmp_path / "withbin.zip",
        {"README.md": b"# Hi", "data.bin": big_binary},
    )

    extractor = ProjectExtractor()
    manifest = await extractor.extract(zip_path)

    assert manifest.total_files == 1  # only README.md counts
    assert manifest.file_categories["other"] == 0
