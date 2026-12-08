"""DatabaseSettings.from_env: which environment means "use a database", and the defaults."""

from mantidprofiler_dashboard.catalog_db import DatabaseSettings


def test_no_database_name_means_files_only():
    assert DatabaseSettings.from_env({}) is None
    assert DatabaseSettings.from_env({"DASHBOARD_DB_NAME": ""}) is None
    # the other variables alone don't switch the database on
    assert DatabaseSettings.from_env({"DASHBOARD_DB_HOST": "db", "DASHBOARD_DB_PASSWORD": "x"}) is None


def test_defaults_with_only_a_name():
    settings = DatabaseSettings.from_env({"DASHBOARD_DB_NAME": "benchmark"})
    assert settings == DatabaseSettings(
        dbname="benchmark", host="127.0.0.1", port=5432, user="dashboard_reader", password=""
    )


def test_every_variable():
    settings = DatabaseSettings.from_env(
        {
            "DASHBOARD_DB_NAME": "benchmark",
            "DASHBOARD_DB_HOST": "db",
            "DASHBOARD_DB_PORT": "6543",
            "DASHBOARD_DB_USER": "someone",
            "DASHBOARD_DB_PASSWORD": "secret",
        }
    )
    assert settings == DatabaseSettings(dbname="benchmark", host="db", port=6543, user="someone", password="secret")


def test_password_kept_out_of_repr():
    # repr is what ends up in logs and tracebacks
    settings = DatabaseSettings(dbname="benchmark", password="secret")
    assert "secret" not in repr(settings)
