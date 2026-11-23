import json
import ntpath
import os
import posixpath
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import __version__


# Precisa ficar igual a JOB_ID_PATTERN de whisper-box.py (o wrapper de host não importa o pacote;
# tests/test_wrapper.py confere a igualdade).
JOB_ID_PATTERN = r"[0-9a-f]{32}"
JOB_ID = re.compile(JOB_ID_PATTERN)
SWEEP_INTERVAL = 3600
# Modelo único do motor. Precisam ficar iguais a MODEL_NAME/MODEL_REPO de whisper-box.py
# (tests/test_wrapper.py confere). Trocar o modelo exige novo pipeline_version (__init__.py).
MODEL_NAME = "large-v3-turbo"
MODEL_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"


def log(event: str, **fields):
    print(json.dumps({"event": event, "timestamp": time.time(), **fields}, ensure_ascii=False),
          file=sys.stderr, flush=True)


def host_join(root: str, *parts: str) -> str:
    """Junta caminhos no estilo do host (Windows ou POSIX), deduzido da raiz informada."""
    join = ntpath.join if "\\" in root or re.match(r"[A-Za-z]:", root) else posixpath.join
    return join(root, *parts)


class BoxError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = 1):
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code


@dataclass(frozen=True)
class Settings:
    state: Path
    inputs: Path
    outputs: Path
    models: Path
    host_root: str = ""

    @classmethod
    def from_env(cls):
        return cls(
            Path(os.getenv("WHISPER_BOX_STATE", "/state")),
            Path(os.getenv("WHISPER_BOX_INPUT", "/input")),
            Path(os.getenv("WHISPER_BOX_OUTPUT", "/output")),
            Path(os.getenv("WHISPER_BOX_MODELS", "/models")),
            os.getenv("WHISPER_BOX_HOST_ROOT", ""),
        )

    def initialize(self):
        for path in (self.state, self.inputs, self.outputs):
            path.mkdir(parents=True, exist_ok=True)


DEFAULT_CPU_THREADS = 4  # igual a DEFAULT_CPUS de whisper-box.py e ao padrao do compose.yaml
DEFAULT_STALL_SECONDS = 1200


def cpu_threads(value=None) -> tuple:
    """Threads de inferência (WHISPER_BOX_CPU_THREADS, inteiro de 1 a 16). Devolve (valor, valido)."""
    raw = os.getenv("WHISPER_BOX_CPU_THREADS") if value is None else value
    if raw in (None, ""):
        return DEFAULT_CPU_THREADS, True
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_CPU_THREADS, False
    return (number, True) if 1 <= number <= 16 else (DEFAULT_CPU_THREADS, False)


def stall_seconds(value=None) -> float:
    """Limite de job sem progresso (WHISPER_BOX_STALL_SECONDS); inválido cai no padrão."""
    raw = os.getenv("WHISPER_BOX_STALL_SECONDS") if value is None else value
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_STALL_SECONDS
    return number if number > 0 else DEFAULT_STALL_SECONDS


def runtime_config(threads=None) -> dict:
    """Configuração de execução registrada em `runtime` nos metadados (auditoria).

    As threads também entram no fingerprint (`effective_config`): medições mostraram que
    2, 3 e 4 threads produzem textos diferentes."""
    value = cpu_threads()[0] if threads is None else threads
    cpus = os.getenv("WHISPER_BOX_CPUS")
    return {"cpu_threads": value, "cpus": cpus if cpus else None}


def effective_config(model_revision: str, language: str = "pt") -> dict:
    if language not in {"pt", "en", "es", "auto"}:
        raise BoxError("invalid_language", "Use pt, en, es ou auto.", 3)
    return {
        "pipeline_version": __version__,
        "model": MODEL_NAME,
        "model_revision": model_revision,
        "device": "cpu",
        "compute_type": "int8",
        "cpu_threads": cpu_threads()[0],  # o numero de threads altera o texto
        "beam_size": 5,
        "language": language,
        "vad_filter": True,
        "condition_on_previous_text": False,
        "chunk_seconds": 300,
    }
