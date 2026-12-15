"""Checks the citability scorer: French patterns, the two upstream bug fixes, the SSR hint."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from citability import analyze_html, count_proper_nouns, score_passage, ssr_hint  # noqa: E402


def abq(text, heading=None):
    return score_passage(text, heading)["breakdown"]["answer_block_quality"]


def test_french_definition_scores_like_english():
    # Without the definition signal both sentences reach 20 (early verb + clarity); with it, the cap of 30.
    fr = abq("Le GEO est une méthode qui rend une page facile à citer par une IA.")
    en = abq("GEO is a method that makes a page easy for an AI to cite.")
    plain = abq("Le GEO est utile pour une page qui doit être citée par une IA.")
    assert fr == en == 30, (fr, en)
    assert plain == 20, plain


def test_french_definition_needs_whole_article():
    # "est lent", "est largement", "sont desservis" start like an article but are not one.
    assert abq("Le service est lent et la page est largement ignorée par les moteurs.") == 20
    assert abq("Les quartiers sont desservis par trois lignes de bus chaque jour.") == 20


def test_french_list_word_needs_boundary():
    def sr(text):
        return score_passage(text)["breakdown"]["structural_readability"]
    plusieurs = sr("La page se lit de plusieurs façons selon le moteur qui la consulte.")
    nombreuses = sr("La page se lit de nombreuses façons selon le moteur qui la consulte.")
    de_plus = sr("De plus, la page se lit vite selon le moteur qui la consulte bien.")
    assert plusieurs == nombreuses, (plusieurs, nombreuses)
    assert de_plus == nombreuses + 4, (de_plus, nombreuses)


def test_french_attribution_detected():
    base = "{} le chômage recule nettement dans les régions du sud cette année"
    without = abq(base.format("Pour beaucoup,"))
    assert abq(base.format("Selon l'INSEE,")) == without + 10
    assert abq(base.format("D'après une étude de")) == without + 10
    assert abq(base.format("According to them,")) == without + 10


def test_paragraph_bonus_reachable():
    p1 = "Un audit GEO mesure la capacité d'une page à être reprise par un moteur de réponse."
    p2 = "Il regarde la structure, les données chiffrées et les sources citées dans chaque bloc."
    html = "<h2>Audit</h2><p>%s</p><p>%s</p>" % (p1, p2)
    block = analyze_html(html)["blocks"][0]
    joined = score_passage(p1 + "\n" + p2)["breakdown"]["structural_readability"]
    flat = score_passage(p1 + " " + p2)["breakdown"]["structural_readability"]
    assert block["breakdown"]["structural_readability"] == joined == flat + 4, (block, joined, flat)


def test_sentence_start_not_proper_noun():
    assert count_proper_nouns("Le chat dort. Le chien mange.") == 0
    assert count_proper_nouns("Le rapport cite Marie Curie. Selon Paris Match, oui.") == 2


def test_top5_average():
    words = "mot " * 25
    sections = [
        "<h2>Bloc %d</h2><p>%s</p>" % (i, text) for i, text in enumerate([
            words,
            "Le GEO est une méthode. " + words,
            "Selon l'INSEE, 42 % des ménages en 2024. " + words,
            "Notre étude montre 12 % de hausse pour 300 clients en 2025. " + words,
            "Par exemple, avec Google, " + words,
            "En d'autres termes, la page doit répondre vite. " + words,
            "Premièrement, étape 1 : vérifier la page. " + words,
        ])
    ]
    result = analyze_html("<html><body>%s</body></html>" % "".join(sections))
    scores = [b["score"] for b in result["blocks"]]
    assert len(scores) == 7 and len(set(scores)) > 1, scores
    assert result["average"] == round(sum(scores) / 7, 1), result["average"]
    assert result["top5_average"] == round(sum(sorted(scores)[-5:]) / 5, 1), result["top5_average"]


def test_no_study_attribution_in_source():
    source = (HERE / "citability.py").read_text(encoding="utf-8")
    for name in ("Princeton", "Georgia Tech", "Bortolato"):
        assert name not in source, name


def test_page_chrome_not_counted():
    words = " ".join(["mot"] * 30)
    html = ("<html><body><header><p>En-tête %s</p></header><nav><ul><li>Menu %s</li></ul></nav>"
            "<main><h2>Isolation</h2><p>Contenu %s</p></main><aside><p>Encadré %s</p></aside>"
            '<div role="dialog"><p>Cookies %s</p></div><footer><p>Pied %s</p></footer></body></html>'
            % ((words,) * 6))
    blocks = analyze_html(html)["blocks"]
    assert [b["heading"] for b in blocks] == ["Isolation"], blocks
    assert blocks[0]["word_count"] == 31 and blocks[0]["preview"].startswith("Contenu"), blocks[0]


def test_ssr_hint_client():
    hint = ssr_hint('<html><body><div id="root"></div><script>x()</script></body></html>')
    assert hint == {"hint": "client", "roots": [{"id": "root", "text_length": 0}]}, hint


def test_ssr_hint_server():
    hint = ssr_hint('<html><body><div id="root"><p>%s</p></div></body></html>' % ("a" * 800))
    assert hint["hint"] == "server", hint
    assert hint["roots"] == [{"id": "root", "text_length": 800}], hint


def test_ssr_hint_unknown_without_root():
    assert ssr_hint('<html><body><div id="wrapper">Bonjour</div></body></html>')["hint"] == "unknown"


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for test in tests:
        try:
            test()
        except Exception as exc:  # report every failing test, then exit non-zero
            failed += 1
            print("FAIL %s: %r" % (test.__name__, exc))
    if failed:
        sys.exit(1)
    print("OK")
