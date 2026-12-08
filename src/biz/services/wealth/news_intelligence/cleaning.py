"""Clean one frozen news article while retaining offsets into the original fields."""

from dataclasses import dataclass, replace
from html import unescape
from html.parser import HTMLParser
import re


CLEANING_VERSION = "news-cleaning-v1"
_SOURCES = {
    "sina": "新浪财经", "wallstreetcn": "华尔街见闻", "10jqka": "同花顺",
    "eastmoney": "东方财富", "yuncaijing": "云财经", "fenghuang": "凤凰新闻",
    "jinrongjie": "金融界", "cls": "财联社", "yicai": "第一财经",
}
_MEDIA = "|".join((*_SOURCES.values(), "新华社", "央视新闻", "证券之星"))
_DATELINE = re.compile(rf"^(?:(?P<media>{_MEDIA})(?:\d{{1,2}}月\d{{1,2}}日\s*电\s*[，、：:]?|消息[，、：:]|消息$)|萨那消息[：:])")
_CREDIT = re.compile(rf"(?:（(?P<wide>{_MEDIA})）|\((?P<narrow>{_MEDIA})\))$|^(?P<line>{_MEDIA})$")
_DATA = re.compile(r"本文数据来源于\s*(?P<source>[^，。；！？\n]+)")
_SPEAKER = re.compile(
    r"据(?P<reported>[^，。；！？：\s]{1,36}?)(?:消息|数据显示)"
    r"|(?:^|[，。；！？：])(?P<speaker>[^，。；！？：\s]{1,36}?(?:医院|政府|国防部|外交部|央行|委员会|交易所|管理局|指挥部|部队|武装|公司))(?:表示|宣布|通报|确认|披露|称)"
)
_UNNAMED = {"交易所", "医院", "政府", "央行", "公司", "有关机构", "相关机构", "消息人士", "知情人士", "匿名人士"}
_BRACKET = re.compile(r"^【([^】]+)】")
_SENTENCES = re.compile(r"[^。！？]+[。！？]*")
_PLACEHOLDER_CHARS = " |｜：:。！？"
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK_TAGS = _HEADINGS | {"p", "div", "br", "li", "ul", "ol", "section", "article", "header",
                           "footer", "main", "aside", "blockquote", "figure", "figcaption",
                           "table", "tr", "td", "th", "dl", "dt", "dd", "pre", "hr"}
_HIDDEN_TAGS = {"script", "style", "template"}
_HTML_TAGS = _BLOCK_TAGS | _HIDDEN_TAGS | {"html", "body", "head", "meta", "link", "title",
                                        "img", "a", "span", "strong", "b", "em", "i", "u",
                                        "font", "small", "sup", "sub", "code", "picture", "source"}


@dataclass(frozen=True, slots=True)
class RawSpan:
    field: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class TextBlock:
    number: int
    role: str
    text: str
    spans: tuple[RawSpan, ...]
    heading_number: int | None = None


@dataclass(frozen=True, slots=True)
class EvidenceSentence:
    number: int
    block_number: int
    text: str
    spans: tuple[RawSpan, ...]


@dataclass(frozen=True, slots=True)
class SourceNote:
    kind: str
    text: str
    name: str | None
    spans: tuple[RawSpan, ...]


@dataclass(frozen=True, slots=True)
class RemovedSpan:
    reason: str
    spans: tuple[RawSpan, ...]


@dataclass(frozen=True, slots=True)
class CleanedArticle:
    display_title: str | None
    title_origin: str
    title_spans: tuple[RawSpan, ...]
    source_display: str
    body_state: str
    blocks: tuple[TextBlock, ...]
    sentences: tuple[EvidenceSentence, ...]
    source_notes: tuple[SourceNote, ...]
    removed_spans: tuple[RemovedSpan, ...]
    compare_text: str


def source_display_name(source: str) -> str:
    return _SOURCES.get(source, source or "来源未标注")


@dataclass(frozen=True, slots=True)
class _VisibleBlock:
    text: str
    positions: tuple[tuple[int, int], ...]
    tag: str = ""

    def slice(self, start=0, end=None):
        text = self.text[start:end]
        left, right = len(text) - len(text.lstrip()), len(text.rstrip())
        return replace(self, text=text[left:right], positions=self.positions[start:end][left:right])

    def spans(self, field, start=0, end=None):
        ranges = []
        for left, right in self.positions[start:end]:
            if ranges and left <= ranges[-1][1]:
                ranges[-1] = ranges[-1][0], max(ranges[-1][1], right)
            else:
                ranges.append((left, right))
        return tuple(RawSpan(field, left, right) for left, right in ranges)


class _VisibleText(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=False)
        self.raw = raw
        self.line_starts = [0, *(match.end() for match in re.finditer("\n", raw))]
        self.blocks = []
        self.container_starts = []
        self.containers = []
        self.promotions = []
        self.sections = {"p": [], "div": []}
        self.hidden = []
        self.parts = []
        self.positions = []
        self.heading = ""
        self.bold = False

    def raw_offset(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def flush(self):
        block = _VisibleBlock("".join(self.parts), tuple(self.positions), self.heading).slice()
        if block.text:
            if self.bold and not self.heading and block.text == "小知识":
                block = replace(block, tag="小知识")
            self.blocks.append(block)
        self.parts.clear()
        self.positions.clear()
        self.bold = False

    def append(self, text, positions):
        for char, span in zip(text, positions, strict=True):
            if char in "\r\n":
                self.flush()
            elif char.isspace():
                if self.parts and self.parts[-1] != " ":
                    self.parts.append(" ")
                    self.positions.append(span)
                elif self.parts and self.positions[-1][1] == span[0]:
                    self.positions[-1] = self.positions[-1][0], span[1]
            else:
                self.parts.append(char)
                self.positions.append(span)

    def handle_data(self, data):
        if not self.hidden:
            start = self.raw_offset()
            self.append(data, ((i, i + 1) for i in range(start, start + len(data))))

    def _entity(self, token):
        if not self.hidden:
            start = self.raw_offset()
            end = start + len(token)
            if self.raw[end:end + 1] == ";":
                end += 1
            text = unescape(self.raw[start:end])
            self.append(text, [(start, end)] * len(text))

    def handle_entityref(self, name):
        self._entity("&" + name)

    def handle_charref(self, name):
        self._entity("&#" + name)

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN_TAGS:
            self.hidden.append(tag)
        if self.hidden:
            return
        start = self.raw_offset()
        if tag in _BLOCK_TAGS:
            self.flush()
        if tag in _HEADINGS:
            self.heading = tag
        if tag in {"b", "strong"} and not self.parts:
            self.bold = True
        if tag in self.sections:
            attrs = dict(attrs)
            container = tag == "div" and attrs.get("id") == "contentApp"
            promotion = "bottomSign" in (attrs.get("class") or "").split()
            self.sections[tag].append((start, container, promotion))
            if container:
                self.container_starts.append(start)
        if tag not in _HTML_TAGS:
            self.handle_data(self.get_starttag_text())

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in _BLOCK_TAGS:
            self.flush()
        if tag == self.heading:
            self.heading = ""
        if tag in self.sections and self.sections[tag]:
            begin, container, promotion = self.sections[tag].pop()
            start = self.raw_offset()
            end = self.raw.index(">", start) + 1
            if container:
                self.containers.append((begin, end))
            if promotion:
                self.promotions.append((begin, end))
        if tag not in _HTML_TAGS:
            start = self.raw_offset()
            self.handle_data(self.raw[start:self.raw.index(">", start) + 1])

    def handle_startendtag(self, tag, attrs):
        if tag in self.sections:
            self.flush()
            if tag == "div" and dict(attrs).get("id") == "contentApp":
                self.container_starts.append(self.raw_offset())
            return
        self.handle_starttag(tag, attrs)
        if tag in _HTML_TAGS:
            self.handle_endtag(tag)


def _visible_blocks(raw, field, source):
    parser = _VisibleText(raw)
    parser.feed(raw)
    parser.close()
    parser.flush()
    if field != "body" or source not in {"同花顺", "10jqka"}:
        return parser.blocks, []
    if len(parser.container_starts) != 1 or len(parser.containers) != 1:
        return parser.blocks, []
    left, right = parser.containers[0]
    intervals = []
    for start, end in sorted(parser.promotions):
        if end > left and start < right:
            continue
        if intervals and start <= intervals[-1][1]:
            intervals[-1] = intervals[-1][0], max(end, intervals[-1][1])
        else:
            intervals.append((start, end))
    if not intervals:
        return parser.blocks, []
    # The parser gives explicit closing positions. Unclosed or ambiguous containers retain their text.
    kept = []
    index = 0
    for block in parser.blocks:
        first, last = block.positions[0][0], block.positions[-1][1]
        while index < len(intervals) and intervals[index][1] <= first:
            index += 1
        if index == len(intervals) or first < intervals[index][0] or last > intervals[index][1]:
            kept.append(block)
    removed = [RemovedSpan("页面推广", (RawSpan(field, start, end),)) for start, end in intervals]
    return kept, removed


def _title_key(text):
    text = text.strip().rstrip("。！？").rstrip()
    if text.startswith("【") and text.endswith("】"):
        text = text[1:-1].strip().rstrip("。！？").rstrip()
    return text


def _usable_title(text):
    key = _title_key(text)
    dateline = _DATELINE.fullmatch(key)
    return bool(key.strip(_PLACEHOLDER_CHARS) and key != "快讯" and key not in _SOURCES.values()
                and not dateline)


def duplicate_title_end(title: str, body: str) -> int:
    """Find a complete, identical leading title at an explicit boundary."""
    if not title:
        return 0
    if bracket := _BRACKET.match(body):
        return bracket.end() if _title_key(title) == _title_key(bracket[1]) else 0
    leading = re.match(r"^[^。！？\n]+[。！？]*", body)
    if leading and _title_key(title) == _title_key(leading[0]):
        return leading.end()
    if re.fullmatch(re.escape(title) + r"\s*\|\s*", body):
        return len(title)
    return 0


def _select_title(raw_title, blocks, source):
    title_blocks, _ = _visible_blocks(raw_title, "title", source)
    title = " ".join(block.text for block in title_blocks)
    first = blocks[0] if blocks else _VisibleBlock("", ())
    bracket = _BRACKET.match(first.text)
    whole_line = bracket and first.text[bracket.end():].strip(_PLACEHOLDER_CHARS) and title == first.text
    if _usable_title(title) and not whole_line:
        end = duplicate_title_end(title, first.text)
        return title, "original", tuple(span for block in title_blocks for span in block.spans("title")), end
    if bracket and _usable_title(bracket[1]) and not _DATELINE.match(bracket[1]):
        extracted = first.slice(*bracket.span(1))
        return extracted.text, "bracket", extracted.spans("body"), bracket.end()
    if first.tag == "h1" and sum(block.tag == "h1" for block in blocks) == 1 and _usable_title(first.text):
        return first.text, "html_h1", first.spans("body"), len(first.text)
    return None, "missing", (), 0


def _split_source_notes(blocks, removed):
    notes = []
    while blocks and (match := _DATELINE.match(blocks[0].text)):
        first = blocks[0]
        spans = first.spans("body", *match.span())
        notes.append(SourceNote("dateline", match[0], match["media"], spans))
        removed.append(RemovedSpan("电头", spans))
        blocks[0] = first.slice(match.end())
        if not blocks[0].text:
            blocks.pop(0)
    while blocks and (match := _CREDIT.search(blocks[-1].text)):
        last = blocks[-1]
        spans = last.spans("body", *match.span())
        notes.append(SourceNote("credit", match[0], match["wide"] or match["narrow"] or match["line"], spans))
        removed.append(RemovedSpan("署名", spans))
        blocks[-1] = last.slice(0, match.start())
        if not blocks[-1].text:
            blocks.pop()
    for block in blocks:
        for match in _DATA.finditer(block.text):
            notes.append(SourceNote("data_source", match[0], match["source"],
                                    block.spans("body", *match.span())))
        for match in _SPEAKER.finditer(block.text):
            name = match["reported"] or match["speaker"]
            offset = match.start() if match["reported"] else match.start("speaker")
            notes.append(SourceNote("speaker", block.text[offset:match.end()],
                                    None if name in _UNNAMED else name,
                                    block.spans("body", offset, match.end())))
    return tuple(sorted(notes, key=lambda note: note.spans[0].start))


def clean_article(title: str, body: str, source: str) -> CleanedArticle:
    raw_blocks, removed = _visible_blocks(body, "body", source)
    display_title, origin, title_spans, end = _select_title(title, raw_blocks, source)
    if end:
        first = raw_blocks[0]
        removed.append(RemovedSpan("标题", first.spans("body", 0, end)))
        raw_blocks[0] = first.slice(end)
        if not raw_blocks[0].text:
            raw_blocks.pop(0)
    source_notes = _split_source_notes(raw_blocks, removed)
    visible = []
    for block in raw_blocks:
        if block.text.strip(_PLACEHOLDER_CHARS):
            visible.append(block)
        else:
            removed.append(RemovedSpan("占位符", block.spans("body")))
    blocks, sentences = [], []
    heading_number = 0
    for number, block in enumerate(visible, 1):
        heading = (block.tag in (_HEADINGS - {"h1"} | {"小知识"}) and number < len(visible)
                   and visible[number].tag not in (_HEADINGS | {"小知识"}))
        if heading:
            heading_number += 1
        blocks.append(TextBlock(number, "heading" if heading else "body", block.text, block.spans("body"),
                                heading_number if heading else None))
        if not heading:
            for match in _SENTENCES.finditer(block.text):
                sentence = block.slice(*match.span())
                if sentence.text:
                    sentences.append(EvidenceSentence(len(sentences) + 1, number, sentence.text,
                                                      sentence.spans("body")))
    state = "BODY" if sentences else "TITLE_ONLY" if display_title else "NO_VISIBLE_TEXT"
    return CleanedArticle(display_title, origin, title_spans, source_display_name(source), state,
                          tuple(blocks), tuple(sentences), source_notes, tuple(removed),
                          "\n".join(block.text for block in blocks))
