"""Pin the exact document handed to a path-based upload adapter."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def verified_upload_path(path, expected_digest=None):
    source = Path(path)
    content = source.read_bytes()
    if not content or (expected_digest and hashlib.sha256(content).hexdigest() != expected_digest):
        raise ValueError("Selected résumé is empty or changed; compare again")
    with TemporaryDirectory(prefix="career-resume-") as directory:
        copy = Path(directory) / source.name
        copy.write_bytes(content)
        yield str(copy)
