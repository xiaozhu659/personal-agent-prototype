"""Download the required Qwen3 embedding files from ModelScope."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from local_embedding import (
    MODEL_NAME, MODEL_REPOSITORY, MODEL_REVISION, default_model_dir,
)


BASE_URL = (
    f"https://www.modelscope.cn/models/{MODEL_REPOSITORY}/resolve/{MODEL_REVISION}"
)
FILES = {
    "config.json": (
        727, "b5bf1f51fc45be473a54718cef92448d90a1be001bf9b9a44b8c7f10a19feaa9",
    ),
    "model.safetensors": (
        1191586416, "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
    ),
    "tokenizer.json": (
        11423705, "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a",
    ),
    "tokenizer_config.json": (
        9706, "253153d0738ceb4c668d2eff957714dd2bea0b56de772a9fdccd96cbf517e6a0",
    ),
    "vocab.json": (
        2776833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
    ),
    "merges.txt": (
        1671853, "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verified(path: Path, expected_size: int, expected_sha256: str) -> bool:
    marker = path.with_name(path.name + ".sha256")
    return (
        path.is_file()
        and path.stat().st_size == expected_size
        and marker.is_file()
        and marker.read_text(encoding="ascii").strip() == expected_sha256
    )


def download_one(name: str, expected_size: int, expected_sha256: str, target: Path) -> None:
    destination = target / name
    if verified(destination, expected_size, expected_sha256):
        print(f"verified {name}")
        return
    partial = destination.with_name(destination.name + ".part")
    offset = partial.stat().st_size if partial.is_file() else 0
    if offset > expected_size:
        partial.unlink()
        offset = 0
    headers = {"User-Agent": "DormAgent-model-installer/1.0"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    request = Request(f"{BASE_URL}/{name}", headers=headers)
    try:
        response = urlopen(request, timeout=60)
    except HTTPError as error:
        if error.code == 416 and offset == expected_size:
            response = None
        else:
            raise
    if response is not None:
        mode = "ab" if offset and response.status == 206 else "wb"
        if mode == "wb":
            offset = 0
        with response, partial.open(mode) as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                written = handle.tell()
                if written % (64 * 1024 * 1024) < len(chunk):
                    print(f"{name}: {written}/{expected_size} bytes", flush=True)
    if partial.stat().st_size != expected_size:
        raise RuntimeError(
            f"{name} size mismatch: {partial.stat().st_size} != {expected_size}"
        )
    actual = sha256(partial)
    if actual != expected_sha256:
        partial.unlink()
        raise RuntimeError(f"{name} SHA-256 mismatch: {actual}")
    partial.replace(destination)
    destination.with_name(destination.name + ".sha256").write_text(
        expected_sha256 + "\n", encoding="ascii",
    )
    print(f"downloaded {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"Download {MODEL_NAME} to the local DormAgent model directory",
    )
    parser.add_argument("--destination", type=Path, default=default_model_dir())
    args = parser.parse_args(argv)
    target = args.destination.expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    print(f"model={MODEL_REPOSITORY}@{MODEL_REVISION}")
    print(f"destination={target}")
    try:
        for name, (size, digest) in FILES.items():
            download_one(name, size, digest, target)
    except (HTTPError, URLError, OSError, RuntimeError) as error:
        print(f"download_failed={error}", file=sys.stderr)
        return 1
    print("download_status=ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
