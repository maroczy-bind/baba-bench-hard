"""Tests for user-supplied game directory and .tar.gz resolution."""

from __future__ import annotations

import io
from pathlib import Path
import tarfile

import pytest

from biy_hard50.game_source import (
    GameSourceError,
    hard50_levels,
    resolve_game_source,
)


def _create_synthetic_game_dir(root: Path, *, include_broken_custom_world: bool = True) -> Path:
    game = root / "Baba Is You"
    (game / "bin64").mkdir(parents=True)
    exe = game / "bin64" / "Chowdren"
    exe.write_bytes(b"\x7fELF-synthetic")
    exe.chmod(0o755)

    baba_world = game / "Data" / "Worlds" / "baba"
    baba_world.mkdir(parents=True)
    (baba_world / "world_data.txt").write_text("[general]\nname=baba\n", encoding="utf-8")
    for spec in hard50_levels():
        (baba_world / f"{spec.level_id}.l").write_bytes(b"ACHITUNG-SYNTHETIC")
        (baba_world / f"{spec.level_id}.ld").write_text(f"[general]\nname={spec.name}\n", encoding="utf-8")

    if include_broken_custom_world:
        custom = game / "Data" / "Worlds" / "my_broken_workshop_pack"
        custom.mkdir(parents=True)
        # Deliberately malformed / missing world_data.txt; must be ignored.
        (custom / "corrupt.ld").write_bytes(b"\xff\xfe\x00not-utf8")

    return game


def test_resolve_directory_ignores_custom_worlds(tmp_path: Path) -> None:
    game_dir = _create_synthetic_game_dir(tmp_path, include_broken_custom_world=True)
    resolved = resolve_game_source(game_dir)
    assert resolved.source_kind == "directory"
    assert resolved.game_root == game_dir.resolve()
    assert resolved.executable.name == "Chowdren"
    assert resolved.warnings == ()


def test_resolve_archive_warns_best_effort_and_strict_rejects(tmp_path: Path) -> None:
    game_dir = _create_synthetic_game_dir(tmp_path / "src")
    archive = tmp_path / "baba_custom.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(game_dir, arcname="Baba Is You")

    cache = tmp_path / "cache"
    resolved = resolve_game_source(archive, cache_dir=cache, strict_481d=False)
    assert resolved.source_kind == "archive"
    assert resolved.archive_sha256 is not None
    assert len(resolved.warnings) == 1
    assert "best-effort" in resolved.warnings[0]

    # Strict 481d mode fails closed on non-481d archive digest.
    with pytest.raises(GameSourceError, match="481d"):
        resolve_game_source(archive, cache_dir=cache, strict_481d=True)


def test_resolve_rejects_missing_hard50_level(tmp_path: Path) -> None:
    game_dir = _create_synthetic_game_dir(tmp_path)
    (game_dir / "Data" / "Worlds" / "baba" / "n1level.ld").unlink()
    with pytest.raises(GameSourceError, match="n1level.ld"):
        resolve_game_source(game_dir)


def test_resolve_rejects_path_traversal_archive(tmp_path: Path) -> None:
    bad_tar = tmp_path / "evil.tar.gz"
    with tarfile.open(bad_tar, "w:gz") as tf:
        info = tarfile.TarInfo("../escape.txt")
        data = b"nope"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    with pytest.raises(GameSourceError, match="Unsafe path"):
        resolve_game_source(bad_tar, cache_dir=tmp_path / "cache")
