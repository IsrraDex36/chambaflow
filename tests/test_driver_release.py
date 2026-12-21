from chambaflow.driver import release_driver


class FakeService:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class FakeDriver:
    def __init__(self):
        self.quit_called = False
        self.service = FakeService()

    def quit(self):
        self.quit_called = True


def test_release_own_browser_calls_quit():
    d = FakeDriver()
    release_driver(d, attached=False)
    assert d.quit_called
    assert not d.service.stopped


def test_release_attached_browser_does_not_quit():
    d = FakeDriver()
    release_driver(d, attached=True)
    assert not d.quit_called
    assert d.service.stopped


def test_release_attached_survives_service_error():
    class BrokenService:
        def stop(self):
            raise RuntimeError("ya muerto")

    d = FakeDriver()
    d.service = BrokenService()
    release_driver(d, attached=True)
    assert not d.quit_called


def test_release_none_is_noop():
    release_driver(None, attached=True)
