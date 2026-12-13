"""Abakkus and Baroda BNP readers (collectors/mf_portfolios/apis2.py): November 2026 files whose names carry no year
are found through the title the page gives each one. Offline: the page is a fixed string."""
from __future__ import annotations

from collectors.mf_portfolios import apis2, find
from collectors.mf_portfolios.houses import BY_KEY


class _R:
    def __init__(self, text):
        self.text, self.status_code, self.headers = text, 200, {}

    def raise_for_status(self):
        pass


class _S:
    def __init__(self, text):
        self._t = text

    def get(self, url, timeout=None):
        return _R(self._t)


ABK = ('<script>self.__next_f.push([1,"{\\"id\\":1,\\"title\\":\\"November 30, 2026\\",\\"downloadUrl\\":null,\\"downloadMedia\\":'
       '{\\"id\\":1475,\\"name\\":\\"Final Monthly Portfolio_30 Nov.xls\\",\\"formats\\":null,'
       '\\"url\\":\\"/uploads/Final_Monthly_Portfolio_30_Nov_5ce44bf36a.xls\\"}},'
       '{\\"id\\":2,\\"title\\":\\"November 30, 2026\\",\\"downloadUrl\\":null,\\"downloadMedia\\":{\\"id\\":9,'
       '\\"url\\":\\"/uploads/Fortnightly_Portfolio_30_Nov_8600d3f54d.xls\\"}}"])</script>')

BB = ('<ul><li><div class="uploadDate">09/12/2026</div><p class="file-name">Monthly Portfolio - all funds as on 30th November '
      '2026</p><a href="https://www.barodabnpparibasmf.in/assets/download_documents/Monthly_Portfolio_BOBBNPMF_30th_Nov_21254.xls">'
      'Download</a></li><li><p class="file-name">Notice: portfolio for 30th November 2026 hosted</p><a href="javascript:;">x</a></li></ul>')


def test_abakkus_title_finds_a_yearless_file(monkeypatch):
    monkeypatch.setattr(apis2, '_session', lambda: _S(ABK))
    monkeypatch.setattr(apis2, 'links_plain', lambda url, **k: [])
    links = apis2.abakkus('2026-11')
    got = find.candidates(links, '2026-11', BY_KEY['abakkus'])
    assert [u.rsplit('/', 1)[-1] for u in got] == ['Final_Monthly_Portfolio_30_Nov_5ce44bf36a.xls']   # fortnightly is not monthly
    assert find.candidates(links, '2025-11', BY_KEY['abakkus']) == []   # the title's year decides


def test_barodabnp_name_beside_the_link(monkeypatch):
    monkeypatch.setattr(apis2, '_session', lambda: _S(BB))
    monkeypatch.setattr(apis2, 'links_plain', lambda url, **k: [])
    links = apis2.barodabnp('2026-11')
    assert len(links) == 1 and links[0][0].startswith('Monthly Portfolio - all funds as on 30th November 2026')
    got = find.candidates(links, '2026-11', BY_KEY['barodabnp'])
    assert got == [links[0][1]]
    assert find.candidates(links, '2025-11', BY_KEY['barodabnp']) == []


def test_jioblackrock_clicks_the_select_itself():
    assert BY_KEY['jioblackrock'].click[0] == 'css=div.ant-select >> nth=1'
