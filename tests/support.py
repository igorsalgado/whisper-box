import json
from pathlib import Path

from whisper_box.config import MODEL_REPO
from whisper_box.model import REQUIRED, model_dir, sha256_file


def install_fake_model(models: Path, revision: str = 'fixture-revision'):
    """Modelo falso com manifesto íntegro (arquivos pequenos, hashes reais)."""
    model_dir(models).mkdir(parents=True, exist_ok=True)
    files = {}
    for name in REQUIRED:
        path = model_dir(models) / name
        path.write_bytes(b'fixture')
        files[name] = {'size': path.stat().st_size, 'sha256': sha256_file(path)}
    (models / 'manifest.json').write_text(json.dumps({'repo': MODEL_REPO, 'revision': revision, 'files': files}))
