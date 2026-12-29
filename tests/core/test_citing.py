"""The citation actions' shared steps (step 8a), with a fake model and search."""

import asyncio
import json
from datetime import date

from sciribe.core.citations import citing as c
from sciribe.core.citations.literature import FOUND

PASSAGE = (
    "Weak ties spread information between groups (Granovetter et al. 1973). "
    "Civic life in the U.S. declined after 1960, e.g. in clubs. "
    "We measured roots in 40 plots."
)
WEAK = {
    "title": "The Strength of Weak Ties",
    "author": [{"family": "Granovetter"}],
    "issued": {"date-parts": [[1973]]},
    "container-title": "American Journal of Sociology",
    FOUND: {"abstract": "Analysis of social networks…", "percentile": 0.999, "venue_id": "S1"},
}
OTHER = {
    "title": "Ties at work",
    "issued": {"date-parts": [[2020]]},
    FOUND: {"abstract": "Strong ties matter more.", "where": "own"},
}


def test_sentences_keep_abbreviations():
    parts = c.sentences(PASSAGE)
    assert len(parts) == 3
    assert parts[1] == "Civic life in the U.S. declined after 1960, e.g. in clubs."


def test_claims_only_on_real_sentences():
    answer = json.dumps(
        {
            "claims": [
                {"sentence": 1, "claim": "weak ties spread information", "search": "weak ties"},
                {"sentence": 9, "claim": "invented", "search": "x"},  # no such sentence
                {"sentence": 1, "claim": "again", "search": "y"},  # once per sentence
            ]
        }
    )
    claims = c.parse_claims("Sure:\n```json\n" + answer + "\n```", 3)
    assert [(k.sentence, k.search) for k in claims] == [(1, "weak ties")]


def test_picks_only_among_candidates():
    answer = json.dumps(
        {
            "papers": [
                {"paper": 1, "stance": "supports", "fit": 3, "reason": "It shows it."},
                {"paper": 7, "stance": "supports", "fit": 3, "reason": "Invented."},
                {"paper": 2, "stance": "related", "fit": 2, "reason": "Only related."},
            ]
        }
    )
    picks, discarded = c.parse_picks(answer, 2)
    # "related" is read (step 8c-3: asked for papers already cited); the run drops it
    # for the others.
    assert [(p.candidate, p.stance, p.fit) for p in picks] == [
        (1, "supports", 3),
        (2, "related", 2),
    ]
    assert discarded == 1


def test_fit_first_then_own_then_impact():
    strong, good = c.Pick(1, "supports", 3, ""), c.Pick(1, "supports", 2, "")
    # the paper's own reference never outweighs a better fit
    assert c.score(strong, WEAK) > c.score(good, OTHER)
    # at the same fit, the own reference wins over an outside paper of no impact
    plain = {"title": "x", "issued": {"date-parts": [[2020]]}, FOUND: {}}
    assert c.score(good, OTHER, today=date(2026, 1, 1)) > c.score(
        good, plain, today=date(2026, 1, 1)
    )
    venue = c.Venue("American Journal of Sociology", 430, 1.75)
    assert c.signals(WEAK, venue) == (
        "top 1% cited in its field · American Journal of Sociology · judged from the abstract"
    )


def run_find(answers, results, passage=PASSAGE):
    asked = []

    async def ask(system, user):
        asked.append(user)
        return answers.pop(0)

    async def search(words):
        return results.get(words, [])

    async def no_venues(ids):
        return {}

    run = asyncio.run(c.find_citations(passage, ask, search, venue_stats=no_venues))
    return run, asked


def test_a_run_finds_supports_and_contradictions():
    claims = {"claims": [{"sentence": 1, "claim": "weak ties", "search": "weak ties networks"}]}
    judged = {
        "papers": [
            {"paper": 2, "stance": "contradicts", "fit": 2, "reason": "Strong ties matter."},
            {"paper": 1, "stance": "supports", "fit": 3, "reason": "Weak ties bridge groups."},
        ]
    }
    run, asked = run_find(
        [json.dumps(claims), json.dumps(judged)], {"weak ties networks": [WEAK, OTHER]}
    )
    (result,) = run.claims
    assert result.sentence == 1 and result.text.startswith("Weak ties spread")
    assert [s.item["title"] for s in result.supports] == ["The Strength of Weak Ties"]
    assert [s.item["title"] for s in result.contradicts] == ["Ties at work"]
    assert result.supports[0].reason == "Weak ties bridge groups."
    assert "[1] The Strength of Weak Ties (1973), American Journal of Sociology" in asked[1]
    assert not run.unreliable


def test_an_unusable_answer_is_asked_again_then_skipped():
    claims = {"claims": [{"sentence": 1, "claim": "a", "search": "weak ties networks"}]}
    run, asked = run_find(
        [json.dumps(claims), "I think paper 1.", "Still not JSON"],
        {"weak ties networks": [WEAK]},
    )
    assert len(asked) == 3 and "Answer only with the JSON." in asked[2]
    assert run.claims[0].skipped and run.unusable == 1


def test_no_claims_and_no_usable_answer():
    run, _ = run_find([json.dumps({"claims": []})], {})
    assert run.claims == [] and not run.problem
    run, _ = run_find(["no", "no"], {})
    assert "can't use the model's answer" in run.problem


def test_one_comment_per_paragraph():
    passage = "Weak ties spread information.\nCivic life declined. Zzq holds."
    claims = {
        "claims": [
            {"sentence": 1, "claim": "weak ties", "search": "weak ties"},
            {"sentence": 2, "claim": "civic decline", "search": "civic"},
            {"sentence": 3, "claim": "zzq", "search": "nothing"},
        ]
    }
    supports = {"papers": [{"paper": 1, "stance": "supports", "fit": 3, "reason": "Shows it."}]}
    answers = [json.dumps(claims), json.dumps(supports), json.dumps(supports)]

    async def ask(system, user):
        return answers.pop(0)

    async def search(words):
        return [] if words in ("nothing", "zzq") else [dict(WEAK)]

    async def no_venues(ids):
        return {}

    run = asyncio.run(c.find_citations(passage, ask, search, venue_stats=no_venues))
    groups = c.comment_groups(run)
    assert [g["sentences"] for g in groups] == [
        ["Weak ties spread information."],
        ["Civic life declined.", "Zzq holds."],
    ]
    first = groups[0]["lines"][0]
    assert first["kind"] == "cite" and first["who"] == "Granovetter 1973"
    assert FOUND not in first["item"] and "id" not in first["item"]
    assert groups[1]["lines"][-1] == {
        "kind": "nomatch",
        "claim": "zzq",
        "sentence": "Zzq holds.",
        "reason": "No supporting paper found.",
    }
    assert c.notice(run) == "Papers found for 2 of 3 claims."


def test_a_sentence_already_citing_is_said_and_read_without_its_citation():
    assert c.without_citations("Weak ties matter \\cite{gran73}.") == "Weak ties matter."
    request = c.claims_request(["Weak ties matter."], {1})
    assert "1. Weak ties matter. [already cites a source]" in request


def test_citation_comments_are_saved():
    from sciribe.core.document.model import comments_from_json, comments_json

    data = [{"id": "c1", "author": "AI", "time": "t", "text": "x", "citations": [{"kind": "cite"}]}]
    assert comments_json(comments_from_json(data))[0]["citations"] == [{"kind": "cite"}]


def test_the_sentence_at_the_cursor_and_its_neighbours() -> None:
    from sciribe.core.citations.citing import sentence_at

    text = "Soil dries. Weak ties spread news,  e.g. jobs.  We measured roots."
    assert sentence_at(text, text.index("ties")) == (
        "Soil dries.",
        "Weak ties spread news, e.g. jobs.",
        "We measured roots.",
    )
    # Just after a full stop is still that sentence; the start of the next is the next.
    assert sentence_at(text, text.index("jobs.") + 5)[1] == "Weak ties spread news, e.g. jobs."
    assert sentence_at(text, text.index("We measured"))[1] == "We measured roots."
    assert sentence_at(text, 0) == ("", "Soil dries.", "Weak ties spread news, e.g. jobs.")
    assert sentence_at(text, len(text))[1:] == ("We measured roots.", "")
    assert sentence_at("   ", 1) == ("", "", "")


def test_the_cursor_s_neighbours_are_context_only() -> None:
    from sciribe.core.citations.citing import claims_request

    asked = claims_request(["Weak ties spread news."], set(), ("Soil dries \\cite{x}.", ""))
    assert asked.startswith("Before the passage (context only, not to be cited): Soil dries.")
    assert "Passage:\n1. Weak ties spread news." in asked
    assert "After the passage" not in asked


def test_one_sentence_pointed_at_is_searched_even_without_a_claim():
    sentence = "During the 2010s, AI rapidly gained momentum in healthcare, as funding grew."
    supports = {"papers": [{"paper": 1, "stance": "supports", "fit": 2, "reason": "Shows it."}]}
    searched = "2010s rapidly gained momentum healthcare funding grew"
    run, asked = run_find(
        [json.dumps({"claims": []}), json.dumps(supports)], {searched: [WEAK]}, sentence
    )
    assert "asked for a citation for this sentence" in asked[0]
    (result,) = run.claims
    assert result.claim == sentence and result.supports
    # Several sentences: the model's "no claims" stands.
    run, asked = run_find([json.dumps({"claims": []})], {})
    assert run.claims == [] and "asked for a citation" not in asked[0]


def test_a_paper_is_suggested_once_where_it_first_fits():
    claims = {
        "claims": [
            {"sentence": 1, "claim": "weak ties", "search": "weak ties networks"},
            {"sentence": 2, "claim": "civic decline", "search": "civic decline"},
        ]
    }
    both = {"papers": [{"paper": 1, "stance": "supports", "fit": 3, "reason": "Fits."}]}
    second = {
        "papers": [
            {"paper": 1, "stance": "supports", "fit": 3, "reason": "Fits too."},
            {"paper": 2, "stance": "supports", "fit": 2, "reason": "Also."},
        ]
    }
    both["papers"].append({"paper": 2, "stance": "contradicts", "fit": 2, "reason": "No."})
    run, _ = run_find(
        [json.dumps(claims), json.dumps(both), json.dumps(second)],
        {"weak ties networks": [WEAK, OTHER], "civic decline": [dict(WEAK), OTHER]},
    )
    first, later = run.claims
    assert [s.item["title"] for s in first.supports] == ["The Strength of Weak Ties"]
    assert first.supports[0].also == ["civic decline"]
    # The later claim gets the next paper, and a note that the first one fits it too.
    assert [s.item["title"] for s in later.supports] == ["Ties at work"]
    assert later.same == [("Granovetter 1973", "weak ties")]
    (group,) = c.comment_groups(run)
    kinds = [(line["kind"], line["claim"]) for line in group["lines"]]
    assert kinds == [
        ("cite", "weak ties"),
        ("contradicts", "weak ties"),
        ("cite", "civic decline"),
        ("same", "civic decline"),
    ]
    assert group["lines"][0]["also"] == ["civic decline"]
    # A contradicting paper is shown once too; here the later claim's support is it.
    assert [x.item["title"] for x in first.contradicts] == ["Ties at work"]
    assert (
        group["lines"][3]["reason"] == "Granovetter 1973, suggested for “weak ties”, fits this too."
    )
    assert c.notice(run) == "Papers found for 2 of 2 claims."


def test_refine_and_cite_sources_markers_and_citations():
    claims = {
        "claims": [
            {"sentence": 1, "claim": "weak ties", "search": "weak ties networks"},
            {"sentence": 2, "claim": "civic decline", "search": "civic decline"},
        ]
    }
    judged = {"papers": [{"paper": 1, "stance": "supports", "fit": 3, "reason": "Fits."}]}
    run, _ = run_find(
        [json.dumps(claims), json.dumps(judged), json.dumps(judged)],
        {"weak ties networks": [WEAK], "civic decline": [OTHER]},
    )
    sources = c.sources_from(run)
    assert [s.n for s in sources] == [1, 2]
    block = c.sources_block(sources)
    assert "[S1] Granovetter 1973: The Strength of Weak Ties" in block
    assert "Supports: “weak ties”" in block and "Abstract: Analysis of social networks" in block
    # The model's markers: unknown numbers dropped, the space before a marker its own.
    text = "Weak ties bridge groups [S1]. Civic life fell [S2, S9]. Roots grow [S7]."
    assert [m[2] for m in c.cite_markers(text, 2)] == [[1], [2], []]
    final, placed = c.with_citations(text, 2, {1: "gran73", 2: "ties20"}, latex=False)
    assert (
        final
        == "Weak ties bridge groups \\cite{gran73}. Civic life fell \\cite{ties20}. Roots grow."
    )
    assert placed == [(" \\cite{gran73}", [1]), (" \\cite{ties20}", [2])]
    latex, _ = c.with_citations(text, 2, {1: "gran73", 2: "ties20"}, latex=True)
    assert latex.startswith("Weak ties bridge groups~\\cite{gran73}.")
    # Step 8c-2d: the rewrite goes in without its markers; each source's place is the
    # new wording from its sentence's start to the marker (a short sentence takes the
    # one before it too).
    assert c.with_citations(text, 2, {}, latex=False)[0] == (
        "Weak ties bridge groups. Civic life fell. Roots grow."
    )
    at = c.marker_sentences(text, 2)
    assert at == {1: "Weak ties bridge groups", 2: "Weak ties bridge groups. Civic life fell"}
    long = "First it was so. Then most civic life fell sharply [S2], as seen."
    assert c.marker_sentences(long, 2) == {2: "Then most civic life fell sharply"}
    # The comment: Find citations' card, the cited paper open (Insert / Dismiss) and
    # knowing both sentences; a claim whose paper wasn't cited said so.
    comment = c.cited_comment(run, sources, {1: at[1]})
    kinds = [(x["kind"], x["claim"], x.get("state", "")) for x in comment["lines"]]
    assert kinds == [("cite", "weak ties", ""), ("nomatch", "civic decline", "")]
    first = comment["lines"][0]
    assert first["revised"] == "Weak ties bridge groups" and first["sentence"]
    assert "change" not in first
    assert comment["lines"][1]["reason"] == "The rewrite doesn't cite its paper."


def test_the_refine_and_cite_prompt_carries_the_sources():
    from sciribe.core.ai import prompts

    prompt = prompts.load("refine_cite")
    user = prompt.render(selection="My passage.", context="", sources="[S1] Lee 2020: A")
    assert "[S1] Lee 2020: A" in user and "My passage." in user
    assert "Cite the numbered sources" in prompt.system and "[S1, S2]" in prompt.system


def test_a_claims_candidates_have_an_abstract_and_the_claim_is_searched_when_few():
    # Step 8c-2b: the model judges by the abstract, so a paper without one isn't sent;
    # with fewer than ENOUGH, the claim itself is searched as well, a paper once.
    bare = {"id": "", "title": "AI in health care", FOUND: {"abstract": ""}}
    other = dict(WEAK, title="Ties in networks", DOI="10.1/other")
    asked = []

    async def search(words):
        asked.append(words)
        return [bare, dict(WEAK)] if words == "ai health" else [dict(WEAK), other]

    claim = c.Claim(1, "AI spread in healthcare", "ai health")
    found = asyncio.run(c.candidates(claim, search))
    assert asked == ["ai health", "AI spread in healthcare"]
    assert [f["title"] for f in found] == [WEAK["title"], "Ties in networks"]


def test_papers_on_a_topic_ranked_for_citing():
    from sciribe.core.citations.literature import cite_rank

    def paper(title, abstract, cited=0, kind="article-journal", preprint=False):
        about = {"abstract": abstract, "cited": cited, "preprint": preprint}
        return {"title": title, "type": kind, FOUND: about}

    query = "machine learning healthcare diagnosis"
    report = paper("AI in healthcare", "Machine learning for diagnosis in healthcare.", 0, "report")
    cited = paper("Deep learning", "Machine learning improves diagnosis in healthcare.", 5000)
    bare = paper("Machine learning healthcare diagnosis", "")
    off = paper("Weak ties", "Social networks and information.", 9000)
    ranked = cite_rank([bare, off, report, cited], query)
    assert ranked[0] is cited and ranked[1] is report and ranked[-1] is bare


def test_a_decade_or_a_number_ends_a_sentence_but_an_initial_does_not():
    # "the 1960s." ended no sentence (its "s" was taken for an initial), 2026-12-18.
    text = (
        "It declined since the 1960s. In this paper we survey. "
        "As J. Smith and Lee et al. said, it held in 2020. Yes."
    )
    assert c.sentences(text) == [
        "It declined since the 1960s.",
        "In this paper we survey.",
        "As J. Smith and Lee et al. said, it held in 2020.",
        "Yes.",
    ]


def test_the_papers_the_model_names_are_read_from_its_answer():
    answer = json.dumps(
        {
            "claims": [
                {
                    "claim": 1,
                    "papers": [
                        {"title": "The Strength of Weak Ties", "first_author": "Granovetter",
                         "year": "1973", "doi": "https://doi.org/10.1086/225469"},
                        {"title": ""},
                        {"title": "B", "year": "n.d.", "doi": "not a doi"},
                        {"title": "C"},
                        {"title": "D"},
                    ],
                },
                {"claim": 7, "papers": [{"title": "Out of range"}]},
            ]
        }
    )  # fmt: skip
    named = c.parse_named(answer, 2)
    assert list(named) == [1] and len(named[1]) == c.NAMED_PER_CLAIM
    first, second = named[1][:2]
    assert (first.first_author, first.year, first.doi) == ("Granovetter", 1973, "10.1086/225469")
    assert second.year is None and second.doi == ""


def test_a_fit_and_a_stance_are_read_as_the_model_writes_them():
    answer = json.dumps(
        {
            "papers": [
                {"paper": "1", "stance": "Support", "fit": "3 (strong)", "reason": "a"},
                {"paper": 2, "stance": "contradicting", "fit": "good", "reason": "b"},
            ]
        }
    )
    picks, discarded = c.parse_picks(answer, 2)
    assert [(p.stance, p.fit) for p in picks] == [("supports", 3), ("contradicts", 2)]
    assert discarded == 0


NAMED_WEAK = {
    "title": "The Strength of Weak Ties",
    "author": [{"family": "Granovetter"}],
    "issued": {"date-parts": [[1973]]},
    "DOI": "10.1086/225469",
    FOUND: {"named": True},  # no abstract: judged from its title
}


def run_named(named_answer, confirmed, found):
    """A run with the third prompt: the model's papers confirmed by `confirmed`."""
    claims = {"claims": [{"sentence": 1, "claim": "weak ties", "search": "weak ties networks"}]}
    judged = {"papers": [{"paper": 1, "stance": "supports", "fit": 3, "reason": "Bridges."}]}
    asked = {"judge": []}

    async def ask(system, user):
        if system == "CLAIMS":
            return json.dumps(claims)
        if system == "NAMED":
            return named_answer
        asked["judge"].append(user)
        return json.dumps(judged)

    async def search(words):
        return found

    async def confirm(papers):
        asked["confirm"] = papers
        return confirmed

    async def no_venues(ids):
        return {}

    run = asyncio.run(
        c.find_citations(
            PASSAGE, ask, search, venue_stats=no_venues,
            systems=("CLAIMS", "JUDGE", "NAMED"), confirm=confirm,
        )
    )  # fmt: skip
    return run, asked


def test_a_paper_the_model_names_and_a_record_confirms_is_judged_with_those_found():
    named = json.dumps(
        {
            "claims": [
                {
                    "claim": 1,
                    "papers": [
                        {
                            "title": "The Strength of Weak Ties",
                            "first_author": "Granovetter",
                            "year": 1973,
                        },
                        {"title": "Made up"},
                    ],
                }
            ]
        }
    )
    run, asked = run_named(named, [NAMED_WEAK, None], [OTHER])
    assert [p.title for p in asked["confirm"]] == ["The Strength of Weak Ties", "Made up"]
    (judge,) = asked["judge"]
    assert "[1] Ties at work" in judge and "[2] The Strength of Weak Ties (1973)" in judge
    assert "Made up" not in judge
    assert "Abstract: (none)" in judge  # judged from its title


def test_a_named_paper_the_search_found_too_is_read_once():
    named = json.dumps(
        {"claims": [{"claim": 1, "papers": [{"title": "The Strength of Weak Ties"}]}]}
    )
    run, asked = run_named(named, [NAMED_WEAK], [WEAK])
    (judge,) = asked["judge"]
    assert judge.count("The Strength of Weak Ties") == 1 and "Analysis of social" in judge
    (result,) = run.claims
    assert "named by the AI, its record checked" in result.supports[0].signals
    assert not result.supports[0].uncertain


def test_without_usable_named_papers_the_run_goes_on():
    run, asked = run_named("not json", [], [WEAK])
    assert "confirm" not in asked and len(asked["judge"]) == 1
    assert run.claims[0].supports and not run.unusable


def test_a_bare_list_is_read_as_the_answer():
    # Qwen 2.5 often leaves out the wrapping object, sometimes in a code block.
    picks, _ = c.parse_picks(
        '```json\n[{"paper": 1, "stance": "supports", "fit": 3, "reason": "a"}]\n```', 2
    )
    assert [p.candidate for p in picks] == [1]
    claims = c.parse_claims('[{"sentence": 1, "claim": "x", "search": "x y"}]', 2)
    assert [k.sentence for k in claims] == [1]
    named = c.parse_named('[{"claim": 1, "papers": [{"title": "T"}]}]', 1)
    assert named[1][0].title == "T"
    # Text with a bracket before the object is still read as the object.
    picks, _ = c.parse_picks(
        'Paper [1] fits. {"papers": [{"paper": 1, "stance": "supports", "fit": 2}]}', 1
    )
    assert [p.fit for p in picks] == [2]


def test_a_claim_says_its_kind():
    answer = json.dumps(
        {
            "claims": [
                {"sentence": 1, "claim": "a", "search": "a b", "kind": "Foundational"},
                {"sentence": 2, "claim": "c", "search": "c d", "kind": "odd"},
                {"sentence": 3, "claim": "e", "search": "e f"},
            ]
        }
    )
    assert [k.kind for k in c.parse_claims(answer, 3)] == ["foundational", "general", "general"]


CLASSIC = {"title": "Old", "issued": {"date-parts": [[1973]]}, FOUND: {"percentile": 0.999}}
RECENT = {"title": "New", "issued": {"date-parts": [[2025]]}, FOUND: {"percentile": 0.6}}


def test_freshness_follows_the_kind_of_claim():
    today, strong = date(2026, 12, 19), c.Pick(1, "supports", 3, "")
    old, new = (c.score(strong, i, today=today, kind="foundational") for i in (CLASSIC, RECENT))
    assert old > new  # a foundational claim: the classic
    old, new = (c.score(strong, i, today=today, kind="current") for i in (CLASSIC, RECENT))
    assert new > old  # a current claim: the recent paper
    best = {
        "title": "x",
        "issued": {"date-parts": [[2026]]},
        FOUND: {"where": "own", "percentile": 1.0, "named": True, "searched": True},
    }
    top = c.Venue("V", h_index=2000)
    assert c.score(strong, best, top, today, "current") < c.score(c.Pick(1, "supports", 4, ""), {})
    weak = c.Pick(1, "supports", 2, "")
    assert c.score(weak, best, top, today, "current") < c.score(strong, {}, today=today)


def test_the_second_paper_is_of_the_other_kind_when_it_fits_as_well():
    def entry(item, fit):
        return (0.0, c.Pick(1, "supports", fit, ""), item, None)

    old2 = {"title": "Older still", "issued": {"date-parts": [[1980]]}}
    chosen = [entry(CLASSIC, 3), entry(old2, 3), entry(RECENT, 3)]
    assert [x[2]["title"] for x in c.other_kind_second(chosen, [])] == ["Old", "New", "Older still"]
    weaker = [entry(CLASSIC, 3), entry(old2, 3), entry(RECENT, 2)]
    assert c.other_kind_second(weaker, []) == weaker  # never one that fits less


def test_a_reprint_is_one_paper_the_earliest_kept():
    original = {"title": "ImageNet classification with deep convolutional neural networks",
                "author": [{"family": "Krizhevsky"}], "issued": {"date-parts": [[2012]]},
                FOUND: {"named": True}}  # fmt: skip
    original = dict(original, author=[{"literal": "Krizhevsky"}])  # as OpenAlex writes it
    reprint = dict(original, issued={"date-parts": [[2017]]}, DOI="10.1145/3065386")
    reprint["author"] = [{"family": "Krizhevsky", "given": "Alex"}]
    reprint[FOUND] = {"abstract": "We trained a large network.", "cited": 90000}
    (one,) = c.one_per_paper([reprint, original])
    assert c._year(one) == 2012 and one[FOUND]["abstract"] == "We trained a large network."
    assert one[FOUND]["named"] and one[FOUND]["searched"]


def test_a_weak_fit_is_not_suggested():
    claims = {"claims": [{"sentence": 1, "claim": "weak ties", "search": "weak ties networks"}]}
    judged = {"papers": [{"paper": 1, "stance": "supports", "fit": 1, "reason": "Loosely."}]}
    run, _ = run_find([json.dumps(claims), json.dumps(judged)], {"weak ties networks": [WEAK]})
    assert not run.claims[0].supports


# Step 8c-3: citations already in the passage ------------------------------------------

CITED_PASSAGE = (
    "Weak ties spread information between groups \\cite{gran73}. "
    "Civic engagement has declined since 1960 \\cite{lee20,ghost}. "
    "Unlike Smith \\cite{smith18}, we find no decline. "
    "Trust is lower in cities \\cite{old99}."
)
LEE = {
    "id": "lee20",
    "title": "Voter turnout in the 2016 election",
    "author": [{"family": "Lee"}],
    "issued": {"date-parts": [[2020]]},
    FOUND: {"abstract": "Turnout among young voters.", "where": "own"},
}
SMITH = {"id": "smith18", "title": "Decline", "author": [{"family": "Smith"}], FOUND: {}}
OLD = {"id": "old99", "title": "Urban trust", "author": [{"family": "Old"}], FOUND: {}}
GRAN = dict(WEAK, id="gran73", **{FOUND: {"abstract": "", "where": "own"}})


def test_cited_keys():
    assert c.cited_keys("A \\cite{a, b} and \\citep[p.~3]{c,a}.") == ["a", "b", "c"]


def test_citations_already_there_are_checked():
    claims = {
        "claims": [
            {"sentence": 1, "claim": "weak ties", "search": "weak ties networks"},
            {"sentence": 2, "claim": "civic decline", "search": "civic decline"},
            {"sentence": 3, "claim": "no decline", "search": "decline", "cited_as": "contrast"},
        ]
    }
    # Sentence 1: the search finds Granovetter too (its abstract fills the reference's).
    judged_1 = {"papers": [{"paper": 2, "stance": "supports", "fit": 3, "reason": "Bridges."}]}
    # Sentence 2: OTHER found; Lee (paper 2) only related.
    judged_2 = {
        "papers": [
            {"paper": 1, "stance": "supports", "fit": 3, "reason": "Civic life fell."},
            {"paper": 2, "stance": "related", "fit": 1, "reason": "About turnout, not civic life."},
        ]
    }
    asked, looked_up = [], []

    async def ask(system, user):
        asked.append(user)
        return [json.dumps(claims), json.dumps(judged_1), json.dumps(judged_2)][len(asked) - 1]

    async def search(words):
        return {"weak ties networks": [OTHER, WEAK], "civic decline": [OTHER]}.get(words, [])

    async def no_venues(ids):
        return {}

    async def cited_papers(keys):
        looked_up.append(keys)
        refs = {"gran73": GRAN, "lee20": LEE, "smith18": SMITH, "old99": OLD}
        return {k: refs.get(k) for k in keys}

    run = asyncio.run(
        c.find_citations(
            CITED_PASSAGE, ask, search, venue_stats=no_venues, cited_papers=cited_papers
        )
    )
    assert looked_up == [["gran73", "lee20", "ghost", "smith18", "old99"]]
    # The claims prompt marks the citing sentences; sentence 4, which the model left
    # out, is checked all the same; the contrast and sentence 4 aren't searched.
    assert "[already cites a source]" in asked[0]
    assert [r.sentence for r in run.claims] == [1, 2, 3, 4]
    first, second, contrast, fourth = run.claims
    # Granovetter, found by the search too, judged as the cited paper, not suggested.
    assert "(already cited)" in asked[1] and asked[1].count("Strength of Weak Ties") == 1
    assert [(x.key, x.verdict) for x in first.checked] == [("gran73", "supports")]
    assert first.supports == [] and first.cited_support  # nothing else suggested
    verdicts = {x.key: x for x in second.checked}
    assert {k: x.verdict for k, x in verdicts.items()} == {"lee20": "doesnt", "ghost": "missing"}
    assert verdicts["lee20"].reason == "About turnout, not civic life."
    assert [s.item["title"] for s in second.supports] == ["Ties at work"]
    assert [(x.key, x.verdict) for x in contrast.checked] == [("smith18", "contrast")]
    assert not contrast.searched and not fourth.searched
    assert [(x.key, x.verdict) for x in fourth.checked] == [("old99", "nocheck")]
    assert len(asked) == 3  # the contrast and the abstract-less one aren't judged
    # The comment: Already cited first; no "No match" for a claim cited well or not searched.
    (group,) = c.comment_groups(run)
    kinds = [(x["kind"], x.get("verdict", ""), x["claim"]) for x in group["lines"]]
    assert kinds == [
        ("cited", "supports", "weak ties"),
        ("cited", "doesnt", "civic decline"),
        ("cited", "missing", "civic decline"),
        ("cite", "", "civic decline"),
        ("cited", "contrast", "no decline"),
        ("cited", "nocheck", fourth.claim),
    ]
    assert group["lines"][2]["who"] == "ghost"
    assert (
        c.notice(run) == "Papers found for 2 of 2 claims; 1 citation doesn't support its sentence."
    )


def test_a_retracted_citation_is_flagged_and_without_the_check_nothing_changes():
    passage = "Weak ties spread information between groups \\cite{gran73}."
    claims = {"claims": [{"sentence": 1, "claim": "weak ties", "search": "weak ties"}]}
    gone = dict(GRAN, **{FOUND: {"abstract": "x", "retracted": True}})

    async def cited_papers(keys):
        return {"gran73": gone}

    answers = [json.dumps(claims), json.dumps({"papers": []})]

    async def ask(system, user):
        return answers.pop(0)

    async def search(words):
        return []

    run = asyncio.run(c.find_citations(passage, ask, search, cited_papers=cited_papers))
    assert [(x.key, x.verdict) for x in run.claims[0].checked] == [("gran73", "retracted")]
    assert c.notice(run).endswith("1 cited paper is retracted.")
    # Without cited_papers (Refine & cite, for now), no check.
    answers[:] = [json.dumps(claims)]
    run = asyncio.run(c.find_citations(passage, ask, search))
    assert run.claims[0].checked == []


def test_cited_details_adds_openalex_and_pubmed():
    import httpx

    from sciribe.core.citations import literature as lit

    def handler(request):
        if "openalex" in str(request.url):
            work = {
                "title": "Voter turnout in the 2016 election",
                "doi": "https://doi.org/10.1/lee",
                "is_retracted": True,
                "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/123"},
            }
            return httpx.Response(200, json={"results": [work]})
        xml = (
            "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article>"
            "<Abstract><AbstractText>Turnout fell.</AbstractText></Abstract>"
            "</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
        )
        return httpx.Response(200, content=xml.encode())

    lit.set_openalex_key("test-key")
    try:
        ref = {"id": "lee20", "title": "Voter turnout in the 2016 election", "DOI": "10.1/lee"}
        own = {"id": "own1", "title": "Mine", "abstract": "My own abstract."}
        out = asyncio.run(lit.cited_details([ref, own], httpx.MockTransport(handler)))
    finally:
        lit.set_openalex_key("")
    assert out[0]["id"] == "lee20" and out[0][FOUND]["retracted"]
    assert out[0][FOUND]["abstract"] == "Turnout fell." and out[0][FOUND]["where"] == "own"
    assert out[1][FOUND]["abstract"] == "My own abstract." and not out[1][FOUND]["retracted"]


def test_refine_and_cite_comment_shows_the_checked_citations():
    # Step 8c-3 increment 3: the same Already cited lines in Refine & cite's card.
    good = c.ClaimResult(1, "Weak ties bridge \\cite{gran73}.", "weak ties")
    good.checked = [c.Checked("gran73", GRAN, "supports")]
    good.searched = True
    bad = c.ClaimResult(2, "Civic life fell \\cite{lee20}.", "civic decline")
    bad.checked = [c.Checked("lee20", LEE, "doesnt", "About turnout.")]
    new = c.Suggestion(dict(OTHER), "supports", "Civic life fell.", "")
    bad.supports = [new]
    run = c.Run(claims=[good, bad])
    sources = c.sources_from(run)
    comment = c.cited_comment(run, sources, {1: "Civic life fell"})
    kinds = [(x["kind"], x.get("verdict", ""), x["claim"]) for x in comment["lines"]]
    # No "No supporting paper found" for the claim its citation supports.
    assert kinds == [
        ("cited", "supports", "weak ties"),
        ("cited", "doesnt", "civic decline"),
        ("cite", "", "civic decline"),
    ]
    assert c.check_clause(run) == "1 citation doesn't support its sentence"
    assert c.check_clause(c.Run(claims=[good])) == ""


def test_citations_already_there_get_the_one_citation_check():
    """Decided 2026-12-28: Find citations judges a citation already there with the check
    Literature review uses (its note read when there is one), and a citation that passed
    before isn't judged again."""
    passage = (
        "Weak ties spread information between groups \\cite{gran73}. "
        "Turnout fell among young voters \\cite{lee20}. "
        "Civic life declined \\cite{old99}."
    )
    claims = {
        "claims": [
            {"sentence": 1, "claim": "weak ties", "search": ""},
            {"sentence": 2, "claim": "turnout", "search": ""},
            {"sentence": 3, "claim": "civic", "search": ""},
        ]
    }
    asked = []

    async def ask(system, user):
        asked.append((system, user))
        if system == "CLAIMS":
            return json.dumps(claims)
        assert system == "CHECK"
        return json.dumps({"checks": [{"citation": 1, "verdict": "supports"}]})

    async def search(words):
        return []

    async def cited_papers(keys):
        return {"gran73": GRAN, "lee20": LEE, "old99": OLD}

    before = c.check_mark("Weak  ties spread information between groups.", "gran73")
    run = asyncio.run(
        c.find_citations(
            passage,
            ask,
            search,
            systems=("CLAIMS", "JUDGE"),
            cited_papers=cited_papers,
            check_system="CHECK",
            notes={"old99": "Civic life declined in the cities studied."},
            passed={before},
        )
    )
    first, second, third = run.claims
    # Passed before (spacing and citations don't matter): not asked again.
    assert [(x.key, x.verdict) for x in first.checked] == [("gran73", "supports")]
    assert [(x.key, x.verdict) for x in second.checked] == [("lee20", "supports")]
    # No abstract, but a reading note: checked by the note.
    assert [(x.key, x.verdict) for x in third.checked] == [("old99", "supports")]
    checks = [u for s, u in asked if s == "CHECK"]
    assert len(checks) == 2 and "Its abstract: Turnout among young voters." in checks[0]
    assert "Its note: Civic life declined" in checks[1]
    assert run.passed == [
        c.check_mark(passage.split(". ")[1], "lee20"),
        c.check_mark("Civic life declined \\cite{old99}.", "old99"),
    ]


def test_check_mark_ignores_citations_spacing_and_case():
    a = c.check_mark("Ties spread news \\cite{x,y}.", "x")
    assert a == c.check_mark("ties  spread news", "x")
    assert a != c.check_mark("Ties spread news.", "y")
    assert a != c.check_mark("Ties spread rumours.", "x")
