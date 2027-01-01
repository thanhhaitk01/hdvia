"""Atomic local snapshots. Checksums detect damage, never grant model approval."""

import json
import os
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from ._data import HEADS, HIDDEN, MAX_SAMPLES, WIDTH, encode

VERSION = "hdvia-multitask-mlp-v1"
MAX_BYTES = 32 * 1024 * 1024


@dataclass
class Model:
    arrays: dict
    meta: dict


def shapes(labels):
    dims = {"W": (WIDTH, HIDDEN), "b": (HIDDEN,)}
    for head, classes in labels.items():
        dims["W_" + head] = (HIDDEN, len(classes))
        dims["b_" + head] = (len(classes),)
    return dims


def checksum(arrays, meta):
    digest = sha256(encode(meta))
    for key in sorted(arrays):
        digest.update(key.encode("ascii"))
        digest.update(arrays[key].tobytes())
    return digest.hexdigest()


def save(model, path):
    import numpy as np

    arrays = model.arrays
    if not all(np.isfinite(v).all() for v in arrays.values()):
        raise ValueError("Non-finite weights")
    payload = encode(dict(model.meta, checksum=checksum(arrays, model.meta)))
    tmp_path = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".hdvia-", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            np.savez(tmp, metadata=np.frombuffer(payload, dtype="u1"), **arrays)
            if tmp.tell() > MAX_BYTES:
                raise ValueError("Checkpoint exceeds the offline size budget")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _validated(metadata):
    labels = metadata.get("labels")
    if (
        metadata.get("version") != VERSION
        or not isinstance(labels, dict)
        or not labels
        or not labels.keys() <= set(HEADS)
    ):
        raise ValueError("Invalid model schema")
    for classes in labels.values():
        if (
            not isinstance(classes, list)
            or not 2 <= len(classes) <= 256
            or any(not isinstance(c, str) or not c.strip() or len(c) > 80 for c in classes)
            or sorted(set(classes)) != classes
        ):
            raise ValueError("Invalid model classes")
    for key in ("train_seen", "dev_seen"):
        values = metadata.get(key)
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= MAX_SAMPLES * 3
            or not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in values)
        ):
            raise ValueError("Invalid split history")
    if (
        type(metadata.get("epoch")) is not int
        or type(metadata.get("best_epoch")) is not int
        or not 0 <= metadata["best_epoch"] <= metadata["epoch"] <= 10_000
        or not isinstance(metadata.get("config"), dict)
        or not isinstance(metadata.get("initial_validation"), dict)
        or set(metadata["train_seen"]) & set(metadata["dev_seen"])
    ):
        raise ValueError("Invalid training metadata")
    return shapes(labels)


def _array(archive, name, shape=None):
    """Validate the declared NPY shape and dtype before allocating any arrays."""
    import numpy as np

    with archive.open(name + ".npy") as f:
        if np.lib.format.read_magic(f) != (1, 0):
            raise ValueError("Unsupported checkpoint header")
        dims, column_major, dtype = np.lib.format.read_array_header_1_0(f)
        if shape is None:
            if len(dims) != 1 or not 0 < dims[0] <= MAX_BYTES or dtype != np.dtype("u1"):
                raise ValueError("Invalid metadata array")
        elif dims != shape or dtype != np.dtype("float32"):
            raise ValueError("Invalid weight array")
        data = f.read()
        if column_major or len(data) != int(np.prod(dims)) * dtype.itemsize:
            raise ValueError("Unexpected array layout")
        return np.frombuffer(data, dtype=dtype).reshape(dims).copy()


def load_checkpoint(path):
    import numpy as np

    try:
        with Path(path).open("rb") as f:
            if os.fstat(f.fileno()).st_size > MAX_BYTES:
                raise ValueError("Oversized checkpoint")
            with ZipFile(f) as archive:
                infos = archive.infolist()
                if (
                    not 5 <= len(infos) <= 3 + len(HEADS) * 2
                    or any(info.compress_type != ZIP_STORED for info in infos)
                    or sum(info.file_size for info in infos) > MAX_BYTES
                ):
                    raise ValueError("Unexpected checkpoint layout")
                meta = json.loads(_array(archive, "metadata").tobytes().decode("utf-8"))
                if not isinstance(meta, dict):
                    raise TypeError("Invalid checkpoint metadata")
                expected = meta.pop("checksum")
                dims = _validated(meta)
                if sorted(archive.namelist()) != sorted(k + ".npy" for k in [*dims, "metadata"]):
                    raise ValueError("Unexpected checkpoint members")
                arrays = {k: _array(archive, k, shape) for k, shape in dims.items()}
    except (BadZipFile, KeyError, EOFError, UnicodeError, TypeError) as exc:
        raise ValueError("Corrupt checkpoint") from exc
    if expected != checksum(arrays, meta) or any(not np.isfinite(a).all() for a in arrays.values()):
        raise ValueError("Invalid checkpoint weights or checksum")
    return Model(arrays, meta)
