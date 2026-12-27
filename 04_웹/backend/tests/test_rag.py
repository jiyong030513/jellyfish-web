"""대비수칙 검색 테스트: numpy로 만든 TF-IDF가 scikit-learn과 같은 결과인지 실제 자료(knowledge/*.md)로 비교한다.

실행: pytest -q   (04_웹/backend 폴더에서, scikit-learn이 없으면 비교 테스트는 건너뜀)
"""
import os
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from jellycast.rag import KnowledgeBase, TfidfIndex  # noqa: E402

QUERIES = [
    "쏘였어요", "해운대 다음 주 가도 돼?", "래시가드 입어야 해?", "노무라입깃해파리 생김새", "식초로 씻어도 돼?",
    "신고 어디서", "수돗물 알코올", "해파리에 쏘였는데 숨이 차요", "해파리  해파리", "해파리\n\t해파리\u3000해파리",
    "hello", "Jellyfish STING first aid", "NOMURA 119 https://www.nifs.go.kr", "İSTANBUL ß ŒUVRE", "e\u0301 가 각",
    "🪼", "🪼🪼 해파리 😱👨‍👩‍👧 쏘였어요!!", "", " ", " \t\n\u3000\xa0 ", "가", "a", "?", "ㅋㅋㅋㅋ", "\x00\x1c해파리",
    "가" * 500, "해파리 쏘임 응급처치 " * 41, ("jellyfish 🪼 해파리 " * 40)[:500], "a b c d " * 62,
]


def random_queries(texts, n=1500):
    """실제 자료에서 아무 데나 잘라 낸 글 + 글자를 마구 섞은 글 (길이 1~500)"""
    rnd = random.Random(0)
    whole = " ".join(texts)
    out = []
    for i in range(n):
        size = rnd.randint(1, 500 if i % 10 == 0 else 50)
        start = rnd.randrange(max(len(whole) - size, 1))
        out.append(whole[start:start + size])
        out.append("".join(rnd.choices(whole + "abcXYZ 🪼😱\n\t", k=size)))
    return out


def texts_of(kb):
    return [f"{c.title} {c.heading} {c.text}" for c in kb.chunks]


def sklearn_scores(texts):
    """예전 코드(scikit-learn)와 같은 방식으로 점수를 구하는 함수"""
    text = pytest.importorskip("sklearn.feature_extraction.text")
    pairwise = pytest.importorskip("sklearn.metrics.pairwise")
    vec = text.TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    matrix = vec.fit_transform(texts)
    return vec, lambda q: pairwise.cosine_similarity(vec.transform([q]), matrix)[0]


def old_search(kb, scores, k=4, min_score=0.03, must_include=()):
    """scikit-learn을 쓰던 search()의 순서 계산 (비교 기준)"""
    forced = []
    for w in must_include:
        forced += [i for i, c in enumerate(kb.chunks) if w in c.heading and i not in forced]
    ranked = [i for i in scores.argsort()[::-1] if scores[i] >= min_score and i not in forced]
    return [kb.chunks[i] for i in (forced + ranked)[:max(k, len(forced))]]


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase(BACKEND / "jellycast" / "knowledge")


def test_점수가_scikit_learn과_같다(kb):
    vec, expected = sklearn_scores(texts_of(kb))
    assert list(kb._index._vocab) == list(vec.get_feature_names_out())
    for q in QUERIES + random_queries(texts_of(kb)):
        np.testing.assert_allclose(kb._index.scores(q), expected(q), rtol=0, atol=1e-12, err_msg=repr(q))


def test_검색_순서가_scikit_learn과_같다(kb):
    _, expected = sklearn_scores(texts_of(kb))
    # 뒤의 네 개는 chat.py가 질문 의도에 따라 실제로 넣는 말
    musts = [(), ("중증", "경증"), ("없는 제목",), ("경증",), ("예방",), ("정보 확인처",), ("[종류]",)]
    for i, q in enumerate(QUERIES + random_queries(texts_of(kb))):
        scores = expected(q) * kb._weights
        for must in (musts if i < len(QUERIES) else [(), musts[i % len(musts)]]):
            for kw in ({}, {"k": len(kb.chunks), "min_score": 0.0}):       # 기본값 + 전체 순위(동점 포함)
                got = kb.search(q, must_include=must, **kw)
                want = old_search(kb, scores, must_include=must, **kw)
                assert [id(c) for c in got] == [id(c) for c in want], (q, must, kw)


def test_내용이_같은_섹션의_동점_순서도_같다():
    texts = ["해파리 쏘임 대처", "예방 수칙 래시가드", "해파리 쏘임 대처", "Jelly 해파리 🪼", "해파리 쏘임 대처"] * 5
    _, expected = sklearn_scores(texts)
    index = TfidfIndex(texts)
    for q in QUERIES + random_queries(texts, 200):
        assert index.scores(q).argsort().tolist() == expected(q).argsort().tolist(), q


def test_빈_질문은_꼭_넣을_섹션만(kb):
    for q in ("", "  \n\t "):
        assert not kb._index.scores(q).any()
        assert kb.search(q) == []
        forced = kb.search(q, must_include=("중증",))
        assert forced and all("중증" in c.heading for c in forced)


def test_서버를_켤_때_scikit_learn을_안_부른다():
    # 이 테스트 파일이 sklearn을 부르므로 새 프로세스에서 확인한다. 검색까지 해 봐도 없어야 한다.
    code = ("import sys, main; from jellycast.chat import kb; assert kb().search('해파리에 쏘였어요'); "
            "print([m for m in ('sklearn', 'scipy') if m in sys.modules])")
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONUTF8": "1"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"
