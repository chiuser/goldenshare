"""Bounded discovery and reading of publicly accessible news pages."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import json
import re
import time
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx


SOURCE_DOMAINS = {
    "yicai": "yicai.com", "sina": "sina.com.cn", "新浪财经": "sina.com.cn",
    "eastmoney": "eastmoney.com", "cls": "cls.cn", "fenghuang": "ifeng.com",
    "10jqka": "10jqka.com.cn", "jinrongjie": "jrj.com.cn", "wallstreetcn": "wallstreetcn.com",
}
EVIDENCE_DOMAINS = frozenset(SOURCE_DOMAINS.values()) | {
    "news.cn", "xinhuanet.com", "gov.cn", "cninfo.com.cn", "sse.com.cn", "szse.cn",
    "cctv.com", "people.com.cn", "stcn.com", "cs.com.cn", "cnstock.com", "thepaper.cn",
    "jiemian.com", "bjnews.com.cn", "gelonghui.com", "reuters.com", "apnews.com", "boj.or.jp",
}
SEARCH_DOMAINS = {"bing.com", "search-api-web.eastmoney.com"}

# The search response and a public article must fit in one bounded read.
MAX_BYTES = 2 * 1024 * 1024


def domain_matches(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def public_url(url, domains):
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.username is not None or parts.port not in (None, 443)
                or not domain_matches(parts.hostname or "", domains)):
            return None
    except ValueError:
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def title_query(title):
    labelled = re.match(r"^【([^】]+)】", title)
    title = labelled[1] if labelled else title.split("|", 1)[0]
    return re.sub(r"^(?:报道[：:]|快讯[：:]|\*ST)", "", " ".join(title.split()))[:100]


def title_overlap(left, right):
    def pairs(value):
        plain = "".join(c for c in value.casefold() if c.isalnum())
        return set(zip(plain, plain[1:]))
    terms = pairs(left)
    return len(terms & pairs(right)) / len(terms) if terms else 0


class _ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.fragments = defaultdict(list)
        self.metadata = {}
        self.credits = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.hidden = tag
        if tag in {"p", "title", "h1", "time"}:
            self.active = tag
        if tag == "time" and (published := dict(attrs).get("datetime")):
            self.metadata.setdefault("time", published)
        if tag == "meta":
            attrs = dict(attrs)
            name = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
            if name and attrs.get("content"):
                self.metadata[name.lower()] = attrs["content"]
        if tag == "br" and self.active:
            self.fragments[self.active].append("\n")

    def handle_endtag(self, tag):
        if self.hidden == tag:
            self.hidden = None
        if self.active == tag:
            self.fragments[tag].append("\n")
            self.active = None

    def handle_data(self, data):
        if self.hidden:
            return
        credit = re.fullmatch(r"[（(]?\s*(?:文章来源|来源)\s*[:：]\s*([\w·]{2,36})\s*[）)]?", data.strip())
        if credit:
            self.credits.append(credit[1])
        if self.active:
            self.fragments[self.active].append(data)

    def page(self):
        title = self.metadata.get("og:title") or "".join(self.fragments["h1"] or self.fragments["title"]).strip()
        published = next((self.metadata[key] for key in (
            "article:published_time", "datepublished", "pubdate", "publishdate", "publish_time", "time",
        ) if key in self.metadata), "".join(self.fragments["time"]).strip())
        body = list(dict.fromkeys(" ".join(line.split()) for line in "".join(self.fragments["p"]).splitlines()
                                  if line.strip()))
        credits = set(self.credits)
        return title, published, body, credits.pop() if len(credits) == 1 else ""


class PublicNewsReader:
    def __init__(self, client):
        self.client = client
        self.searches = {}
        self.pages = {}
        self.hits_by_engine = {}

    def _read(self, url, domains, deadline, *, headers=None):
        # Check each destination, including redirects, before making the request.
        for _ in range(4):
            url = public_url(url, domains)
            if not url:
                return None
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError("补证检索达到窗口截止时间")
            try:
                with self.client.stream("GET", url, timeout=min(5, remaining), headers=headers) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers.get("location", ""))
                        continue
                    response.raise_for_status()
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        if time.time() >= deadline:
                            raise TimeoutError("补证网页读取达到窗口截止时间")
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            return None
                    return url, bytes(content), response.encoding, response.headers.get("content-type", "")
            except httpx.HTTPError:
                if time.time() >= deadline:
                    raise TimeoutError("补证网页请求达到窗口截止时间") from None
                return None
        return None

    def _bing(self, query, deadline):
        address = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
        response = self._read(address, SEARCH_DOMAINS, deadline)
        try:
            feed = ElementTree.fromstring(response[1]) if response else None
        except ElementTree.ParseError:
            feed = None
        return None if feed is None else [
            (entry.findtext("title", ""), entry.findtext("link", ""))
            for entry in feed.findall("./channel/item")
        ]

    def _eastmoney(self, query, deadline):
        # This is the public article search used by the finance site's webpage.
        payload = {"uid": "", "keyword": query, "type": ["cmsArticleWebOld"], "client": "web",
                   "clientType": "web", "clientVersion": "curr", "param": {"cmsArticleWebOld": {
                       "searchScope": "default", "sort": "default", "pageIndex": 1,
                       "pageSize": 10, "preTag": "", "postTag": "",
                   }}}
        params = urlencode({"cb": "cb", "param": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))})
        address = "https://search-api-web.eastmoney.com/search/jsonp?" + params
        response = self._read(address, SEARCH_DOMAINS, deadline, headers={"User-Agent": "Mozilla/5.0"})
        if not response:
            return None
        wrapped = re.fullmatch(rb"\s*cb\((.*)\);?\s*", response[1], re.DOTALL)
        try:
            result = json.loads(wrapped[1])["result"]["cmsArticleWebOld"] if wrapped else None
        except (ValueError, KeyError, TypeError):
            return None
        if not isinstance(result, list):
            return None
        return [(row["title"], row["url"]) for row in result
                if isinstance(row, dict) and isinstance(row.get("title"), str) and isinstance(row.get("url"), str)]

    def search(self, query, deadline):
        if query not in self.searches:
            replies = {"通用搜索": self._bing(query, deadline), "财经新闻搜索": self._eastmoney(query, deadline)}
            self.hits_by_engine[query] = {engine: None if hits is None else len(hits)
                                          for engine, hits in replies.items()}
            valid = [hits for hits in replies.values() if hits is not None]
            self.searches[query] = list(dict.fromkeys(hit for hits in valid for hit in hits)) if valid else None
        return self.searches[query]

    def prefetch(self, queries, deadline):
        missing = [query for query in dict.fromkeys(queries) if query and query not in self.searches]
        if not missing:
            return
        with ThreadPoolExecutor(max_workers=4) as pool:
            for _ in pool.map(lambda query: self.search(query, deadline), missing):
                pass

    def article(self, url, deadline):
        if url not in self.pages:
            response = self._read(url, EVIDENCE_DOMAINS, deadline)
            page = None
            if response:
                final_url, content, encoding, content_type = response
                if "html" in content_type.lower():
                    parser = _ArticleParser()
                    parser.feed(content.decode(encoding or "utf-8", errors="replace"))
                    parser.close()
                    title, published, paragraphs, credit = parser.page()
                    if paragraphs:
                        page = {"url": final_url, "title": title, "published": published, "paragraphs": paragraphs}
                        if credit:
                            page["credit"] = credit
            if page is not None:
                self.pages[url] = page
            return page
        return self.pages[url]
