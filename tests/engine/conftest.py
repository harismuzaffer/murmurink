"""Settings of the engine tests."""


def pytest_configure(config):
    config.addinivalue_line("markers", "not_isolated: the page may not share memory, so the engine has one thread")
