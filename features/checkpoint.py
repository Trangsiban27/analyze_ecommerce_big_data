"""PyTorch-compatible `best.pt` checkpoint saver and torch-optional safe loader.

Uses `torch.save` / `torch.load` when PyTorch is installed (e.g. Google Colab), and falls
back locally (e.g. slim FastAPI Docker containers without 2 GB PyTorch) to PyTorch's
standard ZIP + `data.pkl` layout decoded through a strict `RestrictedUnpickler` allowing
only built-in Python primitive containers and scalars.
"""

from __future__ import annotations

import builtins
import io
import pickle
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

CHECKPOINT_FORMAT_VERSION = "olist-best-v1"

_SAFE_BUILTINS = frozenset(
    {
        "dict",
        "list",
        "tuple",
        "set",
        "frozenset",
        "bytes",
        "bytearray",
        "str",
        "int",
        "float",
        "bool",
    }
)


class _PyTorchTensorGlobalError(pickle.UnpicklingError):
    """Sentinel UnpicklingError raised only when a PyTorch tensor global is encountered."""


class _RestrictedCheckpointUnpickler(pickle.Unpickler):
    """Only allow standard Python primitive types when decoding pure-dict `.pt` archives."""

    def find_class(self, module: str, name: str) -> Any:
        if module == "builtins" and name in _SAFE_BUILTINS:
            return getattr(builtins, name)
        # Allow protocol-2 `torch.save` latin1 byte decoding safely if encountered
        if module == "_codecs" and name == "encode":
            def _safe_codecs_encode(obj: Any, encoding: str = "latin1") -> bytes:
                if isinstance(obj, str) and encoding in {"latin1", "latin-1", "ascii"}:
                    return obj.encode(encoding)
                raise pickle.UnpicklingError(
                    f"Disallowed _codecs.encode call in checkpoint: {type(obj).__name__}, {encoding!r}"
                )

            return _safe_codecs_encode
        if module == "torch" or module.startswith("torch."):
            raise _PyTorchTensorGlobalError(f"PyTorch global in checkpoint: {module}.{name}")
        raise pickle.UnpicklingError(f"Disallowed global in checkpoint: {module}.{name}")


def to_pure_python(value: Any) -> Any:
    """Recursively convert numpy arrays/scalars cleanly to built-in Python primitives."""
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return value
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        return {str(k): to_pure_python(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_pure_python(v) for v in value]
    return str(value)


def save_pt_checkpoint(payload: dict[str, Any], path: str | Path) -> Path:
    """Persist `payload` as a PyTorch-compatible `.pt` ZIP archive."""
    clean_payload = to_pure_python(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    try:
        import torch  # type: ignore[import-not-found]

        torch.save(clean_payload, str(target), pickle_protocol=4)
        return target
    except ImportError:
        pass

    prefix = "best"
    pkl_bytes = pickle.dumps(clean_payload, protocol=4)
    with zipfile.ZipFile(target, mode="w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(f"{prefix}/data.pkl", pkl_bytes)
        zf.writestr(f"{prefix}/version", b"3\n")
        zf.writestr(f"{prefix}/byteorder", b"little")
    return target


def load_pt_checkpoint(path: str | Path) -> dict[str, Any]:
    """Load `best.pt` via restricted ZIP/pickle inspection (or `torch.load` fallback)."""
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Checkpoint file not found: {source}")

    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source, mode="r") as zf:
            pkl_members = [
                name
                for name in zf.namelist()
                if name == "data.pkl" or name.endswith("/data.pkl")
            ]
            if pkl_members:
                raw_pkl = zf.read(pkl_members[0])
                try:
                    loaded = _RestrictedCheckpointUnpickler(io.BytesIO(raw_pkl)).load()
                    if not isinstance(loaded, dict):
                        raise ValueError("Checkpoint payload must be a dictionary.")
                    return loaded
                except _PyTorchTensorGlobalError:
                    # Fallback to PyTorch `weights_only=True` when genuine `torch.*` objects exist
                    pass

    try:
        import torch  # type: ignore[import-not-found]

        loaded = torch.load(str(source), map_location="cpu", weights_only=True)
        if not isinstance(loaded, dict):
            raise ValueError("Checkpoint payload must be a dictionary.")
        return loaded
    except ImportError as exc:
        raise RuntimeError(
            f"Cannot load {source}: checkpoint contains PyTorch tensors requiring `torch`."
        ) from exc
