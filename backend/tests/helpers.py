"""Builds small archives shaped like the ones GitHub sends."""

import io
import tarfile

SHA = "a" * 40


def make_archive(
    files: dict[str, str | bytes], extra: list[tarfile.TarInfo] | None = None
) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            raw = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(f"demo-{SHA}/{path}")
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
        for info in extra or []:
            archive.addfile(info)
    return buffer.getvalue()
