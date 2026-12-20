from pathlib import Path

from footnote.config import Settings
from footnote.models.chat import SwitchyardChat
from footnote.models.clients import switchyard_clients


async def test_no_switchyard_key_means_no_model_clients() -> None:
    async with switchyard_clients(Settings(_env_file=None)) as models:
        assert models.embedder is None
        assert models.reranker is None
        assert models.chat is None


async def test_the_clients_use_the_key_from_the_key_file(tmp_path: Path) -> None:
    key_file = tmp_path / "switchyard-key"
    key_file.write_text("sk-sy-from-file\n")
    settings = Settings(_env_file=None, switchyard_key_file=key_file)

    async with switchyard_clients(settings) as models:
        assert models.embedder is not None
        assert models.reranker is not None
        assert isinstance(models.chat, SwitchyardChat)
        assert models.chat.client.api_key == "sk-sy-from-file"
