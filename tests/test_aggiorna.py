import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
import aggiorna as ag

CONFIG = json.loads((RADICE / "config.json").read_text(encoding="utf-8"))
ORA = datetime(2026, 12, 28, 23, tzinfo=timezone.utc)


def art(titolo, fonte="NASA", data="2026-12-28T10:00:00Z", lingua="en", url=None, sommario=""):
    return ag.articolo(titolo, url or f"https://esempio.it/{abs(hash(titolo + fonte))}", fonte, data, sommario, lingua, 1)


class Prove(unittest.TestCase):
    def test_rss(self):
        xml = b"""<?xml version="1.0"?><rss><channel><item><title>Uno &amp; due</title><link>https://a.it/1</link>
        <pubDate>Mon, 28 Dec 2026 12:45:50 +0000</pubDate><description>&lt;p&gt;Ciao &lt;b&gt;Luna&lt;/b&gt;&lt;/p&gt;</description>
        </item><item><title>Senza data</title><link>https://a.it/2</link></item></channel></rss>"""
        voci = ag.leggi_rss(xml, CONFIG["feed"][0])
        self.assertEqual([(v["titolo"], v["sommario"]) for v in voci], [("Uno & due", "Ciao Luna")])

    def test_api_tiene_solo_le_testate_scelte(self):
        voce = {"title": "T", "url": "https://a", "published_at": "2026-12-28T20:58:44Z", "summary": "s"}
        dati = json.dumps({"results": [{**voce, "news_site": "NASA"}, {**voce, "news_site": "SyFy"}]})
        self.assertEqual(len(ag.leggi_api(dati, CONFIG["api"]["testate"])), 1)

    def test_raggruppa_lo_stesso_fatto_e_preferisce_italiano(self):
        n = ag.seleziona([
            art("Avio's Vega C launches all-Italian IRIDE radar constellation", "NASASpaceflight"),
            art("IRIDE: lanciati i primi sei satelliti radar Nimbus con Vega-C", "ASI", lingua="it"),
        ], CONFIG, ORA)
        self.assertEqual(len(n), 1)
        self.assertEqual((n[0]["fonte"], list(n[0]["altre"])), ("ASI", ["NASASpaceflight"]))

    def test_lanci_diversi_restano_separati(self):
        n = ag.seleziona([art("SpaceX launches 27 Starlink satellites from California"),
                          art("SpaceX launches 29 Starlink satellites from Florida")], CONFIG, ORA)
        self.assertEqual(len(n), 2)

    def test_scarta_vecchi_esclusi_e_link_non_sicuri(self):
        n = ag.seleziona([art("Vecchia", data="2026-12-01T10:00:00Z"), art("APOD: Moon"),
                          art("Cattiva", url="javascript:alert(1)")], CONFIG, ORA)
        self.assertEqual(n, [])

    def test_casi_visti_dal_vivo(self):
        self.assertEqual(ag.pulisci("Un successo italiano […]", 180), "Un successo italiano…")
        n = ag.seleziona([art("What’s Happening in Space Policy December 27"),
                          art("Cinque anni dal lancio del James Webb", lingua="it", sommario="Il lancio del 2021")], CONFIG, ORA)
        self.assertEqual([x["sezione"] for x in n], ["profondo"])

    def test_html_protetto(self):
        n = ag.seleziona([art("Moon &lt;script&gt;x&lt;/script&gt; <b>ok</b>")], CONFIG, ORA)[0]
        self.assertNotIn("<script", ag.blocco(n, 3))


if __name__ == "__main__":
    unittest.main()
