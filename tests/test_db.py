import importlib


def test_init_creates_tables(tmp_data, monkeypatch):
    from app import config, db

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    assert config.DB_PATH.exists()
    with db.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "users" in tables
    assert "settings" in tables
    assert "monitors" in tables
    assert "history" in tables


def test_settings_roundtrip(tmp_data, monkeypatch):
    from app import config, db

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.set_setting("schedule.mode", "cron")
    assert db.get_setting("schedule.mode") == "cron"
    assert db.get_setting("missing", "default") == "default"


def test_monitor_crud(tmp_data, monkeypatch):
    from app import config, db

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_monitor("nginx")
    m = db.list_monitors()
    assert m[0]["name"] == "nginx"
    assert m[0]["enabled"] is True
    db.set_monitor_enabled("nginx", False)
    assert db.list_monitors()[0]["enabled"] is False
    db.remove_monitor("nginx")
    assert db.list_monitors() == []


def test_history_insert_and_list(tmp_data, monkeypatch):
    from app import config, db

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_history(
        container="nginx",
        image="nginx:latest",
        old_id="aaa",
        new_id="bbb",
        result="success",
        message="",
    )
    rows = db.list_history(limit=10)
    assert len(rows) == 1
    assert rows[0]["container"] == "nginx"
    assert rows[0]["result"] == "success"


def test_monitor_tag_strategy(tmp_data, monkeypatch):
    from app import config, db
    import importlib

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_monitor("casby", tag_strategy="newest")
    m = db.list_monitors()[0]
    assert m["tag_strategy"] == "newest"
    db.set_monitor_tag_strategy("casby", "auto")
    assert db.list_monitors()[0]["tag_strategy"] == "auto"
