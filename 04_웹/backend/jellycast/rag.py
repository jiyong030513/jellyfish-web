"""대비수칙 RAG: knowledge/*.md를 섹션 단위로 쪼개 색인하고, 질문과 관련된 섹션만 찾아 준다.

- 00_답변원칙.md 는 검색 대상이 아니라 시스템 프롬프트(규칙)로 항상 들어간다.
- 01~04 파일은 '## ' 제목 단위로 잘라 검색한다.
- 검색은 글자 n-gram TF-IDF라서 한국어 형태소 분석기나 임베딩 API 없이 동작한다.
- TF-IDF는 numpy로 직접 계산한다. scikit-learn을 불러오면 서버 시작이 느려지고 메모리를 많이 써서 뺐다.
  결과가 scikit-learn과 같은지는 tests/test_rag.py 가 비교한다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

RULES_FILE_PREFIX = "00_"
PRIORITY_WEIGHT = {"1": 1.0, "2": 0.9, "3": 0.8, "4": 0.7}


@dataclass
class Chunk:
    file: str
    title: str          # 문서 제목 (front matter의 '문서')
    heading: str        # 섹션 제목 (## ...)
    text: str           # 섹션 본문
    meta: dict = field(default_factory=dict)

    @property
    def source(self) -> dict:
        return {"기관": self.meta.get("기관", ""), "url": self.meta.get("출처URL", "")}

    def as_context(self) -> str:
        return f"(출처: {self.meta.get('기관', '')})\n## {self.heading}\n{self.text}"


def _parse_front_matter(raw: str) -> tuple[dict, str]:
    """'---' 로 감싼 머리말을 dict 로, 나머지를 본문으로 돌려준다."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", raw, re.S)
    if not m:
        return {}, raw
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, raw[m.end():]


def _split_sections(body: str) -> list[tuple[str, str]]:
    sections, heading, buf = [], None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if heading and "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = line[3:].strip(), []
        elif heading is not None:
            buf.append(line)
    if heading and "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    return sections


def _char_ngrams(text: str, min_n: int = 2, max_n: int = 4) -> list[str]:
    """낱말마다 앞뒤에 공백을 붙여 글자 min_n~max_n개 묶음으로 자른다 (scikit-learn analyzer="char_wb"와 같은 규칙)."""
    grams = []
    for word in text.lower().split():
        word = f" {word} "
        for n in range(min_n, max_n + 1):
            grams += [word[i:i + n] for i in range(max(len(word) - n, 0) + 1)]
            if len(word) <= n:      # 낱말이 묶음보다 짧으면 한 번만 센다
                break
    return grams


class TfidfIndex:
    """글자 2~4개 묶음 TF-IDF + 코사인 유사도.

    scikit-learn의 TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)로 만든 벡터에
    cosine_similarity를 구한 것과 같은 값이다 (차이는 소수점 13자리 아래의 계산 오차뿐).
    """

    def __init__(self, texts: list[str]):
        counts = [Counter(_char_ngrams(t)) for t in texts]
        self._vocab = {g: i for i, g in enumerate(sorted(set().union(*counts)))}
        df = np.zeros(len(self._vocab))
        for c in counts:
            df[[self._vocab[g] for g in c]] += 1
        self._idf = np.log((1 + len(texts)) / (1 + df)) + 1
        # 행 = 글자 묶음, 열 = 문서. 섹션이 수십 개뿐이라 희소 행렬 없이도 1MB가 안 된다.
        self._matrix = np.zeros((len(self._vocab), len(texts)))
        for j, c in enumerate(counts):
            idx, values = self._vector(c)
            self._matrix[idx, j] = values

    def _vector(self, counts: Counter) -> tuple[np.ndarray, np.ndarray]:
        """색인에 있는 글자 묶음의 (번호, 정규화한 TF-IDF 값). 번호 오름차순."""
        found = sorted((self._vocab[g], n) for g, n in counts.items() if g in self._vocab)
        idx = np.array([i for i, _ in found], dtype=np.intp)
        tf = np.log(np.array([n for _, n in found], dtype=float)) + 1
        values = tf * self._idf[idx]
        norm = np.sqrt((values * values).sum())
        return idx, values / norm if norm else values

    def scores(self, query: str) -> np.ndarray:
        """문서마다 질문과의 코사인 유사도 (겹치는 글자 묶음이 없으면 0)"""
        idx, values = self._vector(Counter(_char_ngrams(query)))
        return (self._matrix[idx] * values[:, None]).sum(axis=0)


class KnowledgeBase:
    def __init__(self, folder: str | Path):
        folder = Path(folder)
        self.rules = ""
        self.chunks: list[Chunk] = []
        for path in sorted(folder.glob("*.md")):
            meta, body = _parse_front_matter(path.read_text(encoding="utf-8"))
            if path.name.startswith(RULES_FILE_PREFIX):
                self.rules = body.strip()
                continue
            for heading, text in _split_sections(body):
                self.chunks.append(Chunk(path.name, meta.get("문서", path.stem), heading, text, meta))
        if not self.chunks:
            raise RuntimeError(f"{folder} 에서 검색할 섹션을 찾지 못했습니다.")

        # 한국어는 띄어쓰기 단위가 들쭉날쭉해서 글자 2~4개 묶음으로 색인한다.
        self._index = TfidfIndex([f"{c.title} {c.heading} {c.text}" for c in self.chunks])
        # 우선순위가 높은 자료(01 응급처치)가 비슷한 점수면 먼저 뽑히도록 가중치를 준다.
        self._weights = np.array([PRIORITY_WEIGHT.get(c.meta.get("우선순위", "")[:1], 0.8) for c in self.chunks])

    def search(self, query: str, k: int = 4, min_score: float = 0.03,
               must_include: tuple[str, ...] = ()) -> list[Chunk]:
        """질문과 비슷한 섹션 k개. must_include 에 든 단어가 제목에 있는 섹션은 항상 넣는다."""
        scores = self._index.scores(query) * self._weights
        forced: list[int] = []
        for w in must_include:  # must_include 순서대로 (응급이면 '중증'이 맨 앞)
            forced += [i for i, c in enumerate(self.chunks) if w in c.heading and i not in forced]
        ranked = [i for i in scores.argsort()[::-1] if scores[i] >= min_score and i not in forced]
        return [self.chunks[i] for i in (forced + ranked)[:max(k, len(forced))]]
