"""The keep-alive reads the browser's text to decide whether the site is asleep, broken, up or still loading."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('site_keepalive', Path(__file__).parents[1] / 'scripts' / 'site_keepalive.py')
ka = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ka)


def test_sleep_page_is_asleep():
    text = 'Zzzz\nThis app has gone to sleep due to inactivity. Would you like to wake it back up?\nYes, get this app back up!'
    assert ka.page_state(text) == 'asleep'


def test_site_page_is_awake():
    assert ka.page_state('Dashboard\nToday\nData to 16 Dec 2026\n87 filings') == 'awake'


def test_error_page_is_error():
    assert ka.page_state('Oh no.\nError running app.') == 'error'


def test_blank_or_booting_is_loading():
    assert ka.page_state('') == 'loading'
    assert ka.page_state('Your app is in the oven') == 'loading'


def test_the_redesigned_page_counts_as_awake():
    # 29 Dec 2026: the site was up and three runs said it was not, because the new pages have no "Data to" strip
    assert ka.page_state('Insiders\nThis week\nFilings to 29 Dec 2026. Public filings from NSE') == 'awake'
    assert ka.page_state('Skip to main content\nInsiders\nThis week\nMy stocks') == 'loading'   # the menu alone is not a page
