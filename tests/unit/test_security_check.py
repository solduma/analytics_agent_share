from analytics_agent_core import security_check
from cryptography.fernet import Fernet


def test_hash_text_for_string_matches_known_value() -> None:
    assert (
        security_check.hash_text("analytics-agent")
        == "c8c355af63902e3ff3460ee4bd1655d6d4da2fdad28ff05b24a5e654210ffaef"
    )


def test_verify_integrity_returns_true_for_same_text() -> None:
    hash_value = security_check.hash_text("hello")

    assert security_check.verify_integrity("hello", hash_value) is True


def test_verify_integrity_returns_false_for_changed_text() -> None:
    hash_value = security_check.hash_text("hello")

    assert security_check.verify_integrity("hello!", hash_value) is False


def test_encrypt_and_decrypt_text_round_trip() -> None:
    key = Fernet.generate_key()
    encrypted = security_check.encrypt_text("secret text", key=key)

    assert encrypted != "secret text"
    assert security_check.decrypt_text(encrypted, key=key) == "secret text"


def test_encrypt_and_decrypt_text_with_environment_key(monkeypatch) -> None:
    monkeypatch.setenv(security_check.ENCRYPTION_KEY_ENV_VAR, Fernet.generate_key().decode("utf-8"))
    encrypted = security_check.encrypt_text("memory payload")

    assert security_check.decrypt_text(encrypted) == "memory payload"


def test_security_dir_and_key_file_are_created_automatically(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv(security_check.ENCRYPTION_KEY_ENV_VAR, raising=False)
    monkeypatch.setenv(security_check.SECURITY_DIR_ENV_VAR, str(tmp_path / "security"))

    encrypted = security_check.encrypt_text("rag payload")
    key_path = security_check.get_encryption_key_path()

    assert encrypted != "rag payload"
    assert security_check.get_security_dir_path().exists() is True
    assert key_path.exists() is True
    assert security_check.decrypt_text(encrypted) == "rag payload"
