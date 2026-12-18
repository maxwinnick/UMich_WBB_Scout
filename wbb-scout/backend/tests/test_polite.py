import itertools
import threading
import time

from app.etl.ingest_rosters import Polite, _forbidden


def test_spacing_per_host_is_measured_from_the_last_request():
    pol = Polite(delay=0.2)
    stamps: list[float] = []

    def hit():
        pol._wait("example.edu", 0.2)
        stamps.append(time.monotonic())

    threads = [threading.Thread(target=hit) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stamps.sort()
    assert all(b - a >= 0.19 for a, b in itertools.pairwise(stamps))


def test_other_hosts_do_not_wait():
    pol = Polite(delay=5)
    pol._wait("a.edu", 5)
    t = time.monotonic()
    pol._wait("b.edu", 5)
    assert time.monotonic() - t < 0.5


def test_never_requested_paths():
    assert _forbidden("https://x.com/services/roster.ashx")
    assert _forbidden("https://x.com/sports/wbb/roster?print=true")
    assert not _forbidden("https://x.com/sports/womens-basketball/roster/2021-22")
