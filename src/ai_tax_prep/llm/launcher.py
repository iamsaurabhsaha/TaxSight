"""Lifecycle for an optional, local-only Ollama companion to the web UI."""

import os
import shutil
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ai_tax_prep.config.settings import Settings
from ai_tax_prep.llm.general import local_url


@contextmanager
def local_ollama(settings: Settings) -> Iterator[None]:
    """Reuse existing servers. Only stop a child that TaxSight started itself."""
    child = None
    if settings.auto_start_ollama and local_url(settings) == "http://127.0.0.1:11434":
        executable = shutil.which("ollama")
        mac_binary = Path("/Applications/Ollama.app/Contents/Resources/ollama")
        if not executable and mac_binary.is_file():
            executable = str(mac_binary)
        model_dir = Path(os.getenv("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
        if executable and (model_dir / "manifests").is_dir():
            try:
                with socket.create_connection(("127.0.0.1", 11434), timeout=0.5):
                    pass
            except ConnectionRefusedError:
                env = {**os.environ, "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_NO_CLOUD": "1"}
                try:
                    child = subprocess.Popen(
                        [executable, "serve"],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except OSError:
                    pass  # The built-in guide remains available.
            except OSError:
                pass
    try:
        yield
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
