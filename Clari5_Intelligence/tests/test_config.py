from datetime import timedelta

from clari5.clock import FixedClock
from clari5.config import load_settings


def test_paths_from_env_override(tmp_path):
    s = load_settings(env={"CLARI5_DATA_DIR": str(tmp_path / "d"), "CLARI5_VAULT_DIR": str(tmp_path / "v")})
    assert s.data_dir == (tmp_path / "d").resolve()
    assert s.store_path.name == "store.db"
    assert s.run.people.reviewer == "Neeta Kini"
    assert s.run.schedule.research_cutoff.hour == 5


def test_default_data_dir_is_sibling(tmp_path):
    s = load_settings(env={})
    assert s.data_dir.name == "data"
    assert s.data_dir.parent == s.project_dir.parent


def test_secrets_from_env_file_and_redaction(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / ".env").write_text("OPENROUTER_API_KEY=sk-secret-123\nOPENROUTER_MODELS=a/b:free\nOLD_API_KEY=old-secret-9\n",
                            encoding="utf-8")
    s = load_settings(data_dir=d, env={})
    assert s.secrets.get("OPENROUTER_MODELS") == "a/b:free"
    assert "sk-secret-123" not in repr(s.secrets) and "old-secret-9" not in repr(s.secrets)
    assert s.secrets.redact("error with sk-secret-123 inside") == "error with *** inside"
    assert s.secrets.redact("old-secret-9") == "***"


def test_fixed_clock_moves_only_when_told():
    c = FixedClock("2026-12-20T21:00:00")
    a = c.now()
    assert c.now() == a
    c.advance(timedelta(hours=8))
    assert c.now().hour == 5
    assert str(c.now().tzinfo) == "Asia/Kolkata"
