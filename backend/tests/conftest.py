import pytest


@pytest.fixture(autouse=True)
def isolated_member_participation(monkeypatch):
    # Existing parser fixtures exercise the complete roster. Policy regression
    # tests explicitly enable the production pause window.
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{}')


@pytest.fixture(autouse=True)
def fresh_settings():
    """A setting one test saves must not still be in force while the next one runs."""
    import app_config
    app_config.reset_cache()
    yield
    app_config.reset_cache()
    try:
        if app_config.stored():
            with app_config.store.engine.begin() as conn:
                conn.execute(app_config.table.delete())
            app_config.reset_cache()
    except Exception:
        pass
