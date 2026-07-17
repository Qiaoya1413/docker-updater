import importlib


def test_password_hash_verify(tmp_data, monkeypatch):
    from app import auth, config, db

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(auth)
    h = auth.hash_password("secret")
    assert auth.verify_password("secret", h)
    assert not auth.verify_password("wrong", h)


def test_session_token_roundtrip(tmp_data, monkeypatch):
    from app import auth, config, db

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(auth)
    token = auth.create_session_token("admin")
    assert auth.verify_session_token(token) == "admin"
    assert auth.verify_session_token("bad.token") is None
