"""文献检索工具：Semantic Scholar / arXiv / Crossref。

直译自 v1 server/papers-mcp.js（MCP server → ADK FunctionTool），
包括那些踩出来的兜底路径：
  - S2 免费额度经常 429 → 退避重试
  - 老期刊的 JSTOR DOI 常不在 S2 的 DOI 索引里 → 绕 Crossref 拿标题再按标题匹配
  - bibtex 优先取 arXiv 官方端点 / DOI 内容协商，最后才落到 S2

为什么不用裸 WebSearch 查文献：搜索结果里的题录是模型自己转述的，很容易把年份、
期刊、作者拼错，甚至编造出不存在的条目。这里 bibtex 由数据源给出，agent 只负责
把它写进 .bib —— 引用不可能是编的。

v2 新增：get_bibtex 返回的每个条目 key 都记进 CitationLedger，回合结束后用它
核对 .bib 里有没有凭空出现的条目（见 core/bib.py）。
"""

from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Optional

import httpx

S2 = "https://api.semanticscholar.org/graph/v1"
ARXIV = "http://export.arxiv.org/api/query"
TIMEOUT = 25.0
UA = "PaperStudio/2.0 (local research tool)"

S2_FIELDS = ("paperId,title,abstract,year,venue,publicationVenue,authors.name,citationCount,"
             "influentialCitationCount,externalIds,openAccessPdf,tldr,publicationTypes")


class CitationLedger:
    """记录本回合通过 get_bibtex 真实取回的条目 key。"""

    def __init__(self) -> None:
        self.keys: set[str] = set()
        self.raw: dict[str, str] = {}

    def record(self, bibtex: str) -> None:
        for m in re.finditer(r"@\w+\s*\{\s*([^,\s]+)\s*,", bibtex):
            self.keys.add(m.group(1))
            self.raw[m.group(1)] = bibtex


_ledger: Optional[CitationLedger] = None


def set_ledger(ledger: Optional[CitationLedger]) -> None:
    global _ledger
    _ledger = ledger


def _headers(accept: str = "application/json") -> dict[str, str]:
    h = {"Accept": accept, "User-Agent": UA}
    key = os.environ.get("S2_API_KEY") or ""
    if key:
        h["x-api-key"] = key
    return h


async def _get(url: str, *, accept: str = "application/json") -> Any:
    """带退避重试的 GET。S2 免费额度经常 429，退避后再试一次就过了。"""
    last: Optional[Exception] = None
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
        for attempt in range(3):
            try:
                r = await client.get(url, headers=_headers(accept))
            except Exception as e:
                last = RuntimeError(f"请求失败: {e}")
                await asyncio.sleep(0.8 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                last = RuntimeError(f"接口返回 {r.status_code}（限流或临时故障），稍后再试")
                await asyncio.sleep(1.2 * (attempt + 1))
                continue
            if r.status_code >= 400:
                e = RuntimeError(f"接口返回 {r.status_code}: {r.text[:200]}")
                setattr(e, "status", r.status_code)
                raise e
            return r.json() if accept == "application/json" else r.text
    raise last or RuntimeError("请求失败")


# ---------- 标识符 ----------


def _s2_id(raw: str) -> Optional[str]:
    s = str(raw).strip()
    m = (re.search(r"(?:doi[:.]?\s*|doi\.org/)(10\.\S+)", s, re.I)
         or re.match(r"^(10\.\d{4,9}/\S+)$", s))
    if m:
        return f"DOI:{m.group(1).rstrip('.,;')}"
    m = re.search(r"(?:arxiv[:\s]*|arxiv\.org/(?:abs|pdf)/)([\w.\-/]+?)(?:v\d+)?(?:\.pdf)?$", s, re.I)
    if m:
        return f"ARXIV:{m.group(1)}"
    if re.match(r"^[0-9a-f]{40}$", s, re.I):
        return s
    if s.lower().startswith("s2:"):
        return s[3:]
    if s.lower().startswith("corpusid:"):
        return s
    return None


async def _match_by_title(title: str) -> dict[str, Any]:
    url = (f"{S2}/paper/search/match?query={httpx.QueryParams({'q': title})['q']}"
           f"&fields=paperId,title,year,authors.name,externalIds")
    j = await _get(url)
    hit = (j or {}).get("data", [None])[0]
    if not hit:
        raise RuntimeError(f"按标题没匹配到论文: {title}")
    return hit


async def _title_from_crossref(doi: str) -> str:
    """老期刊的 JSTOR DOI 常常不在 S2 的 DOI 索引里（直接查会 404），
    但论文本身是收录了的 —— 绕一下 Crossref 拿到标题，再按标题匹配回来。"""
    j = await _get(f"https://api.crossref.org/works/{httpx.QueryParams({'q': doi})['q']}")
    t = ((j or {}).get("message", {}).get("title") or [None])[0]
    if not t:
        raise RuntimeError("Crossref 没有这条 DOI 的标题")
    return t


async def _s2_paper(id_or_title: str, fields: str) -> dict[str, Any]:
    key = _s2_id(id_or_title)

    async def fetch(k: str) -> dict[str, Any]:
        from urllib.parse import quote
        return await _get(f"{S2}/paper/{quote(k, safe='')}?fields={fields}")

    if not key:
        return await fetch((await _match_by_title(str(id_or_title)))["paperId"])
    try:
        return await fetch(key)
    except RuntimeError as e:
        if getattr(e, "status", None) != 404:
            raise
        title = (await _title_from_crossref(key[4:])) if key.startswith("DOI:") else str(id_or_title)
        return await fetch((await _match_by_title(title))["paperId"])


# ---------- 格式化 ----------


def _who(authors: list[str]) -> str:
    if len(authors) > 4:
        return f"{', '.join(authors[:3])} 等 {len(authors)} 人"
    return ", ".join(authors)


def _fmt_s2(p: dict[str, Any], i: Optional[int] = None) -> str:
    authors = [a.get("name", "") for a in (p.get("authors") or [])]
    venue = (p.get("publicationVenue") or {}).get("name") or p.get("venue") or ""
    ext = p.get("externalIds") or {}
    ids = []
    if ext.get("DOI"):
        ids.append(f"DOI:{ext['DOI']}")
    if ext.get("ArXiv"):
        ids.append(f"arXiv:{ext['ArXiv']}")
    ids.append(f"S2:{p.get('paperId')}")
    lines = [
        f"{f'{i}. ' if i is not None else ''}{p.get('title')}",
        f"   {_who(authors)}{f' · {p['year']}' if p.get('year') else ''}"
        f"{f' · {venue}' if venue else ''} · 被引 {p.get('citationCount', '?')}",
        f"   id: {'  '.join(ids)}",
    ]
    tldr = (p.get("tldr") or {}).get("text")
    if tldr:
        lines.append(f"   TLDR: {tldr}")
    elif p.get("abstract"):
        a = re.sub(r"\s+", " ", p["abstract"])
        lines.append(f"   摘要: {a[:320]}{'…' if len(a) > 320 else ''}")
    if (p.get("openAccessPdf") or {}).get("url"):
        lines.append(f"   PDF: {p['openAccessPdf']['url']}")
    return "\n".join(lines)


_ENT = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "#39": "'"}


def _unescape(s: str) -> str:
    return re.sub(r"&(amp|lt|gt|quot|apos|#39);", lambda m: _ENT[m.group(1)], s)


def _tag(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}(?:\s[^>]*)?>([\s\S]*?)</{tag}>", block)
    return _unescape(re.sub(r"\s+", " ", m.group(1)).strip()) if m else ""


def _parse_arxiv(xml: str) -> list[dict[str, Any]]:
    out = []
    for chunk in xml.split("<entry>")[1:]:
        b = chunk.split("</entry>")[0]
        raw_id = _tag(b, "id")
        cat = re.search(r'<arxiv:primary_category[^>]*term="([^"]+)"', b)
        out.append({
            "id": re.sub(r"^https?://arxiv\.org/abs/", "", raw_id),
            "title": _tag(b, "title"),
            "authors": [_unescape(m.group(1).strip())
                        for m in re.finditer(r"<name>([\s\S]*?)</name>", b)],
            "summary": _tag(b, "summary"),
            "published": _tag(b, "published")[:10],
            "cat": cat.group(1) if cat else "",
            "doi": _tag(b, "arxiv:doi"),
            "journal": _tag(b, "arxiv:journal_ref"),
        })
    return out


def _fmt_arxiv(p: dict[str, Any], i: Optional[int] = None) -> str:
    return "\n".join([
        f"{f'{i}. ' if i is not None else ''}{p['title']}",
        f"   {_who(p['authors'])} · {p['published']}{f' · {p['cat']}' if p['cat'] else ''}"
        f"{f' · 已发表于 {p['journal']}' if p['journal'] else ''}",
        f"   id: arXiv:{re.sub(r'v\\d+$', '', p['id'])}"
        f"{f'  DOI:{p['doi']}' if p['doi'] else ''}",
        f"   摘要: {p['summary'][:320]}{'…' if len(p['summary']) > 320 else ''}",
        f"   PDF: https://arxiv.org/pdf/{p['id']}",
    ])


# ---------- 工具函数（交给 ADK FunctionTool） ----------


async def search_semantic_scholar(
    query: str, limit: int = 10, year: str = "", venue: str = "",
    fields_of_study: str = "", open_access_only: bool = False,
) -> str:
    """按关键词检索 Semantic Scholar（全学科 2 亿+ 论文，含被引数、TLDR、开放获取 PDF）。

    找相关工作、查某个主题的代表文献、看一篇文章被引多少，都用这个。
    返回结果里的 id 可以直接喂给 get_bibtex。

    Args:
        query: 检索词，英文效果最好，例如 "experimental asset market insider information"
        limit: 返回条数，1-50，默认 10
        year: 年份过滤，如 "2015-" 或 "2018-2023"
        venue: 期刊/会议过滤，逗号分隔，如 "American Economic Review,Econometrica"
        fields_of_study: 学科过滤，如 "Economics" 或 "Computer Science"
        open_access_only: 只要能下到 PDF 的
    """
    params: dict[str, Any] = {"query": query, "limit": max(1, min(50, limit)), "fields": S2_FIELDS}
    if year:
        params["year"] = year
    if venue:
        params["venue"] = venue
    if fields_of_study:
        params["fieldsOfStudy"] = fields_of_study
    if open_access_only:
        params["openAccessPdf"] = ""
    try:
        j = await _get(f"{S2}/paper/search?{httpx.QueryParams(params)}")
    except Exception as e:
        return f"Semantic Scholar 检索失败: {e}"
    data = j.get("data") or []
    if not data:
        return f"没有结果。检索词: {query}"
    head = f"Semantic Scholar 共 {j.get('total', len(data))} 条，返回前 {len(data)} 条："
    return "\n\n".join([head, *(_fmt_s2(p, i + 1) for i, p in enumerate(data))])


async def search_arxiv(query: str, limit: int = 10, sort_by: str = "relevance") -> str:
    """检索 arXiv 预印本（最新工作、还没正式发表的 working paper 用这个）。

    经济学在 econ.* / q-fin.*，计算机在 cs.*。支持 arXiv 原生语法，
    如 ti:"..." au:"..." cat:cs.CL。

    Args:
        query: 检索词；含冒号时按 arXiv 原生语法透传，否则按全字段检索
        limit: 返回条数，1-50，默认 10
        sort_by: relevance | lastUpdatedDate | submittedDate
    """
    from urllib.parse import quote
    q = query if ":" in query else f"all:{query}"
    url = (f"{ARXIV}?search_query={quote(q)}&start=0&max_results={max(1, min(50, limit))}"
           f"&sortBy={sort_by}&sortOrder=descending")
    try:
        xml = await _get(url, accept="application/atom+xml")
    except Exception as e:
        return f"arXiv 检索失败: {e}"
    lst = _parse_arxiv(xml)
    if not lst:
        return f"arXiv 没有结果。检索词: {q}"
    return "\n\n".join([f"arXiv 返回 {len(lst)} 条：",
                        *(_fmt_arxiv(p, i + 1) for i, p in enumerate(lst))])


async def get_bibtex(ids: list[str]) -> str:
    """拿到论文的正式 bibtex 条目。

    传 DOI、arXiv 号、S2 paperId，或者直接传论文标题（会自动匹配）。
    **写 \\cite 之前必须先用这个把条目取回来写进 .bib** —— 不允许凭记忆手写题录。

    Args:
        ids: 标识符或论文标题的列表，如
             ["10.1257/aer.20181169", "arXiv:2301.00001", "Rational Expectations..."]
    """
    out: list[str] = []
    for raw in ids[:20]:
        try:
            bib = await _bibtex_for(raw)
            out.append(bib)
            if _ledger is not None:
                _ledger.record(bib)
        except Exception as e:
            out.append(f"% 取不到 bibtex({raw}): {e}")
    return "\n\n".join(out)


async def _bibtex_for(raw: str) -> str:
    ident = _s2_id(raw)
    # arXiv 官方 bibtex 端点最干净，优先用
    if ident and ident.startswith("ARXIV:"):
        try:
            bib = await _get(f"https://arxiv.org/bibtex/{ident[6:]}", accept="text/plain")
            if bib.strip().startswith("@"):
                return bib.strip()
        except Exception:
            pass
    # DOI 内容协商：Crossref/DataCite 直接吐 bibtex，权威且不需要 key
    if ident and ident.startswith("DOI:"):
        try:
            bib = await _get(f"https://doi.org/{ident[4:]}", accept="application/x-bibtex")
            if bib.strip().startswith("@"):
                return bib.strip()
        except Exception:
            pass
    j = await _s2_paper(raw, "title,citationStyles,externalIds")
    bib = (j.get("citationStyles") or {}).get("bibtex")
    if not bib:
        raise RuntimeError(f"没拿到 bibtex: {raw}")
    return bib.strip()


async def paper_details(paper_id: str, references: bool = False,
                        citations: bool = False, limit: int = 15) -> str:
    """查一篇论文的详情：摘要、被引数，以及它引用了谁 / 谁引用了它。

    顺着文献网络找相关工作、确认某个说法出自哪篇，用这个。

    Args:
        paper_id: DOI、arXiv 号、S2 paperId，或论文标题
        references: 列出它引用的文献（参考文献）
        citations: 列出引用它的文献
        limit: 引用列表条数，默认 15
    """
    # 嵌套字段只能到 references.authors 这一层，写 references.authors.name 会 400
    extra = ",".join(filter(None, [
        "references.title,references.year,references.authors,references.externalIds,"
        "references.citationCount" if references else "",
        "citations.title,citations.year,citations.authors,citations.externalIds,"
        "citations.citationCount" if citations else "",
    ]))
    try:
        p = await _s2_paper(paper_id, S2_FIELDS + (f",{extra}" if extra else ""))
    except Exception as e:
        return f"查询失败: {e}"

    parts = [_fmt_s2(p)]
    if p.get("abstract"):
        parts.append(f"摘要全文:\n{p['abstract']}")

    def brief(x: dict[str, Any], i: int) -> str:
        a = [n.get("name", "") for n in (x.get("authors") or [])]
        ext = x.get("externalIds") or {}
        ids = (f"DOI:{ext['DOI']}" if ext.get("DOI")
               else f"arXiv:{ext['ArXiv']}" if ext.get("ArXiv")
               else f"S2:{x.get('paperId')}")
        return (f"{i + 1}. {x.get('title')} — {', '.join(a[:3])}{' 等' if len(a) > 3 else ''}"
                f"{f', {x['year']}' if x.get('year') else ''} "
                f"(被引 {x.get('citationCount', '?')}) {ids}")

    if references and p.get("references"):
        refs = p["references"][:limit]
        parts.append(f"参考文献（前 {len(refs)} 条）:\n"
                     + "\n".join(brief(x, i) for i, x in enumerate(refs)))
    if citations and p.get("citations"):
        cits = sorted(p["citations"], key=lambda c: -(c.get("citationCount") or 0))[:limit]
        parts.append(f"引用它的文献（按被引排序，前 {len(cits)} 条）:\n"
                     + "\n".join(brief(x, i) for i, x in enumerate(cits)))
    return "\n\n".join(parts)


PAPER_FUNCTIONS = [search_semantic_scholar, search_arxiv, get_bibtex, paper_details]
