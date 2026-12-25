"""云南大学官方活动、竞赛通知与校园亮点来源同步。

仅读取学校官网和经学校机构目录确认的学院官网公开页；公众号文章正文如果触发
微信验证，本模块不会访问或绕过验证。活动保留公众号原文链接，并记录官网核验页。
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .time_utils import shanghai_today

BASE_URL = "https://www.ynu.edu.cn/"
HOME_URL = urljoin(BASE_URL, "index.htm")
ACTIVITY_LIST_URLS = (
    urljoin(BASE_URL, "whxy/wthd.htm"),
    urljoin(BASE_URL, "whxy/jzlt.htm"),
)
WECHAT_INDEX_URL = urljoin(BASE_URL, "ydrm/sjmt.htm")
NEWS_INDEX_URL = urljoin(BASE_URL, "ydyw.htm")
COMPETITION_NOTICE_INDEX_URL = (
    "https://xkjs.ynu.edu.cn/XKJS/YNU/NoticeBulletin"
)
COMPETITION_NOTICE_PAGE_URL_TEMPLATE = (
    "https://xkjs.ynu.edu.cn/NoticeBulletin4Index/Search"
    "?CategoryCode=%E9%80%9A%E7%9F%A5%E5%85%AC%E5%91%8A&Domain=ynu"
    "&PageIndex={page}&PageSize=20"
)
SREES_HOME_URL = "https://www.srees.ynu.edu.cn/"
SREES_ACTIVITY_INDEX_URL = (
    "https://www.srees.ynu.edu.cn/xksz/dqkxx/dqkxx_xwkx/"
    "dqkxx_hdgg.htm"
)
SREES_CURATED_ACTIVITY_URLS = (
    "https://www.srees.ynu.edu.cn/info/1033/6747.htm",
    "https://www.srees.ynu.edu.cn/info/1033/6687.htm",
    "https://www.srees.ynu.edu.cn/info/1038/6711.htm",
)
JWC_PRACTICE_INDEX_URL = "https://jwc.ynu.edu.cn/sjjxk.htm"
OFFICIAL_SOURCE_HOSTS = {
    "www.ynu.edu.cn", "www.srees.ynu.edu.cn", "xkjs.ynu.edu.cn",
    "jobs.ynu.edu.cn", "jwc.ynu.edu.cn",
}
# The job platform embeds public recruitment posters from this CDN. These URLs
# may be indexed as evidence, but the CDN is not an HTML/JSON fetch target.
JOBFAIR_ASSET_HOSTS = {
    "o.bysjy.com.cn",
    "yun-campus-res.oss-cn-shenzhen.aliyuncs.com",
}
# This exact legacy HTTP object was checked against HTTPS: both returned the
# same SHA-256. Do not upgrade other HTTP poster URLs without checking them.
JOBFAIR_VERIFIED_HTTPS_UPGRADES = {
    "http://yun-campus-res.oss-cn-shenzhen.aliyuncs.com/docxtohtml/20260506/"
    "1778046640-1772.png":
        "https://yun-campus-res.oss-cn-shenzhen.aliyuncs.com/docxtohtml/20260506/"
        "1778046640-1772.png",
}
MAX_RESPONSE_BYTES = 3_000_000
REQUEST_TIMEOUT_SECONDS = 7
CATALOG_TTL_SECONDS = 6 * 60 * 60
FAILURE_COOLDOWN_SECONDS = 20 * 60
RECENT_HIGHLIGHT_DAYS = 90
MAX_ACTIVITY_INDEX_PAGES = 12
# The public social-media index spans 12 pages; stop_before still bounds the date window.
MAX_RECENT_INDEX_PAGES = 12
MAX_SREES_INDEX_PAGES = 4
MAX_SREES_ARTICLE_DETAILS = 24
MAX_YNU_ACTIVITY_DETAILS = 24
MAX_JWC_NOTICE_DETAILS = 12
COMPETITION_NOTICE_LOOKBACK_DAYS = 120
MAX_COMPETITION_NOTICE_INDEX_PAGES = 12
MAX_COMPETITION_NOTICE_DETAILS = 36
JOBFAIR_LIST_URL = (
    "https://jobs.ynu.edu.cn/index/loadpanellist"
    "?panel_type=21&count=100&panel_content=0&panel_id=6879"
)
JOBFAIR_DETAIL_URL_TEMPLATE = "https://jobs.ynu.edu.cn/detail/jobfair?id={fair_id}"
MAX_UPCOMING_JOBFAIRS = 24

_SYNC_LOCK = threading.Lock()
_LAST_ATTEMPT: dict[str, float] = {}
_CatalogSignature = tuple[int, int, int, int] | None
_MEMORY_CATALOG: dict[
    str, tuple[float, _CatalogSignature, dict[str, Any], str | None]
] = {}


class SourceSyncError(RuntimeError):
    """官方索引不可用或页面结构无法识别。"""


class _SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if (parsed.scheme != "https" or parsed.hostname not in OFFICIAL_SOURCE_HOSTS
                or parsed.hostname != urlparse(req.full_url).hostname):
            raise URLError("官网页面重定向到非白名单地址，已拒绝")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_html(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in OFFICIAL_SOURCE_HOSTS:
        raise SourceSyncError("仅允许读取白名单内云南大学官方站点的 HTTPS 页面")
    request = Request(
        url,
        headers={
            "User-Agent": "YXY-Campus-Activity-Reader/1.0",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with build_opener(_SameHostRedirect()).open(
                request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            final_url = urlparse(response.geturl())
            if (final_url.scheme != "https"
                    or final_url.hostname not in OFFICIAL_SOURCE_HOSTS
                    or final_url.hostname != parsed.hostname):
                raise SourceSyncError("官网页面最终地址不在白名单内")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise SourceSyncError("官网页面超过安全读取上限")
            charset = response.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        error_label = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
        raise SourceSyncError(f"读取云南大学官网失败：{error_label}（{url}）") from exc


def _fetch_json(url: str) -> dict[str, Any]:
    """Read a bounded JSON response from an allowlisted official host."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in OFFICIAL_SOURCE_HOSTS:
        raise SourceSyncError("仅允许读取白名单内云南大学官方站点的 HTTPS 数据")
    request = Request(
        url,
        headers={
            "User-Agent": "YXY-Campus-Activity-Reader/1.0",
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://jobs.ynu.edu.cn/index",
        },
    )
    try:
        with build_opener(_SameHostRedirect()).open(
                request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            final_url = urlparse(response.geturl())
            if (final_url.scheme != "https"
                    or final_url.hostname not in OFFICIAL_SOURCE_HOSTS
                    or final_url.hostname != parsed.hostname):
                raise SourceSyncError("官网数据最终地址不在白名单内")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise SourceSyncError("官网数据超过安全读取上限")
            charset = response.headers.get_content_charset() or "utf-8"
        payload = json.loads(raw.decode(charset, errors="replace"))
    except SourceSyncError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        error_label = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
        raise SourceSyncError(f"读取云南大学官方数据失败：{error_label}（{url}）") from exc
    if not isinstance(payload, dict):
        raise SourceSyncError("云南大学官方数据响应不是JSON对象")
    return payload


class _ActivityCardParser(HTMLParser):
    """提取首页 swiper-slide 中的标题、时间、地点和链接。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.slide_depth = 0
        self.capture_tag: str | None = None
        self.capture_field: str | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        classes = set((values.get("class") or "").split())
        if tag == "li" and "swiper-slide" in classes:
            if self.current is None:
                self.current = {"title": "", "time_text": "", "location": "", "url": ""}
                self.slide_depth = 1
            else:
                self.slide_depth += 1
        if self.current is None:
            return
        if tag == "a" and not self.current["url"]:
            self.current["url"] = values.get("href", "")
        if tag == "h3":
            self.capture_tag, self.capture_field = tag, "title"
        elif tag == "h4" and "ico1" in classes:
            self.capture_tag, self.capture_field = tag, "time_text"
        elif tag == "h4" and "ico2" in classes:
            self.capture_tag, self.capture_field = tag, "location"

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.capture_field:
            self.current[self.capture_field] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == self.capture_tag:
            self.capture_tag = self.capture_field = None
        if tag == "li" and self.current is not None:
            self.slide_depth -= 1
            if self.slide_depth <= 0:
                card = {key: value.strip() for key, value in self.current.items()}
                if card["title"] and card["url"] and card["time_text"]:
                    self.cards.append(card)
                self.current = None
                self.slide_depth = 0


class _LinkParser(HTMLParser):
    """读取索引页锚点，保留可见文字和 title 属性。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "a":
            values = dict(attrs)
            self.current = {
                "url": values.get("href", ""),
                "title": values.get("title", ""),
                "text": "",
            }
        elif tag == "span" and self.current:
            title = dict(attrs).get("title", "")
            if title:
                self.current["title"] = title

    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.current["text"] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current is not None:
            link = {key: value.strip() for key, value in self.current.items()}
            if link["url"]:
                self.links.append(link)
            self.current = None


class _NewsCardParser(HTMLParser):
    """提取云大要闻列表中的发布日期、标题、摘要和详情链接。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.li_depth = 0
        self.capture_tag: str | None = None
        self.capture_field: str | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        classes = set((values.get("class") or "").split())
        if tag == "li":
            if self.current is None:
                self.current = {"date": "", "title": "", "summary": "", "url": ""}
                self.li_depth = 1
            else:
                self.li_depth += 1
        if self.current is None:
            return
        if tag == "a" and not self.current["url"]:
            self.current["url"] = values.get("href", "")
        if tag == "p":
            self.capture_tag, self.capture_field = tag, "date"
        elif tag == "h3":
            self.capture_tag, self.capture_field = tag, "title"
        elif tag == "h4" and ("p1" in classes or "l2" in classes):
            self.capture_tag, self.capture_field = tag, "summary"

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.capture_field:
            self.current[self.capture_field] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == self.capture_tag:
            self.capture_tag = self.capture_field = None
        if tag == "li" and self.current is not None:
            self.li_depth -= 1
            if self.li_depth <= 0:
                card = {key: re.sub(r"\s+", " ", value).strip()
                        for key, value in self.current.items()}
                if card["url"] and card["title"]:
                    self.cards.append(card)
                self.current = None
                self.li_depth = 0


class _SreesArticleParser(HTMLParser):
    """提取地球科学学院文章标题与正文可见文字。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.body_parts: list[str] = []
        self.capture_title = False
        self.body_depth = 0
        self.skip_depth = 0
        self.skip_tag: str | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        if tag == "title":
            self.capture_title = True
        if tag == "div" and values.get("id") == "vsb_content" and not self.body_depth:
            self.body_depth = 1
            return
        if self.body_depth and not self.skip_depth:
            if tag in {"script", "style"}:
                self.skip_depth = 1
                self.skip_tag = tag
                return
            if tag == "div":
                self.body_depth += 1
            if tag in {"p", "br", "h1", "h2", "h3", "li"}:
                self.body_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self.capture_title:
            self.title_parts.append(data)
        if self.body_depth and not self.skip_depth:
            self.body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.capture_title = False
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth = 0
                self.skip_tag = None
            return
        if self.body_depth and tag == "div":
            self.body_depth -= 1
        if self.body_depth and tag in {"p", "br", "h1", "h2", "h3", "li"}:
            self.body_parts.append(" ")


class _YnuActivityArticleParser(HTMLParser):
    """提取云南大学校级详情页的表格字段和正文可见文字。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.body_parts: list[str] = []
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] | None = None
        self.current_cell: list[str] | None = None
        self.capture_title = False
        self.body_depth = 0
        self.skip_depth = 0
        self.skip_tag: str | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        if tag == "title":
            self.capture_title = True
        if tag == "tr" and self.current_row is None:
            self.current_row = []
        if tag in {"td", "th"} and self.current_row is not None:
            self.current_cell = []
        if tag == "div" and values.get("id") == "vsb_content" and not self.body_depth:
            self.body_depth = 1
            return
        if self.body_depth and not self.skip_depth:
            if tag in {"script", "style"}:
                self.skip_depth = 1
                self.skip_tag = tag
                return
            if tag == "div":
                self.body_depth += 1
            if tag in {"p", "br", "h1", "h2", "h3", "li"}:
                self.body_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self.capture_title:
            self.title_parts.append(data)
        if self.current_cell is not None:
            self.current_cell.append(data)
        if self.body_depth and not self.skip_depth:
            self.body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.capture_title = False
        if self.current_cell is not None and tag in {"td", "th"}:
            self.current_row.append(" ".join(self.current_cell))
            self.current_cell = None
        if tag == "tr" and self.current_row is not None:
            self.table_rows.append([re.sub(r"\s+", " ", cell).strip()
                                    for cell in self.current_row])
            self.current_row = None
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth = 0
                self.skip_tag = None
            return
        if self.body_depth and tag == "div":
            self.body_depth -= 1
        if self.body_depth and tag in {"p", "br", "h1", "h2", "h3", "li"}:
            self.body_parts.append(" ")


class _CompetitionNoticeIndexParser(HTMLParser):
    """读取学科竞赛系统公告表格中的标题、详情链接与发布日期。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.notices: list[dict[str, str]] = []
        self.row: dict[str, Any] | None = None
        self.cell: list[str] | None = None
        self.link: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        if tag == "tr" and self.row is None:
            self.row = {"cells": [], "link": None}
        if self.row is None:
            return
        if tag in {"td", "th"}:
            self.cell = []
        elif tag == "a" and self.cell is not None:
            self.link = {"url": values.get("href", ""), "text": ""}

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)
        if self.link is not None:
            self.link["text"] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.link is not None:
            if self.row is not None and self.link.get("url"):
                self.row["link"] = dict(self.link)
            self.link = None
        elif tag in {"td", "th"} and self.row is not None and self.cell is not None:
            self.row["cells"].append(re.sub(r"\s+", " ", " ".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            link = self.row.get("link") or {}
            title = re.sub(r"\s+", " ", str(link.get("text") or "")).strip()
            url = str(link.get("url") or "").strip()
            if title and url and "/NoticeBulletin/Detail/" in url:
                published_text = next((cell for cell in self.row["cells"]
                                       if _parse_published_date(cell)), "")
                published = _parse_published_date(published_text)
                self.notices.append({
                    "title": title,
                    "url": url,
                    "published_at": published.isoformat() if published else "",
                    "published_text": published_text,
                })
            self.row = None
            self.cell = None
            self.link = None


class _CompetitionNoticeDetailParser(HTMLParser):
    """提取竞赛通知的标题、发布日期和正文段落；不解析图片附件文字。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.date_parts: list[str] = []
        self.body_parts: list[str] = []
        self.capture_title = False
        self.capture_date = False
        self.content_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        classes = set((values.get("class") or "").split())
        if tag == "h1" and "c-xkjs-page-detail--title" in classes:
            self.capture_title = True
        if tag == "div" and "c-xkjs-page-detail--date" in classes:
            self.capture_date = True
        if tag == "div" and "c-xkjs-page-detail--Text" in classes:
            self.content_depth = 1
            self.body_parts.append("\n")
            return
        if self.content_depth:
            if tag == "div":
                self.content_depth += 1
            if tag in {"p", "h2", "h3", "h4", "li", "br"}:
                self.body_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.capture_title:
            self.title_parts.append(data)
        if self.capture_date:
            self.date_parts.append(data)
        if self.content_depth:
            self.body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1":
            self.capture_title = False
        if tag == "div" and self.capture_date:
            self.capture_date = False
        if self.content_depth:
            if tag in {"p", "h2", "h3", "h4", "li", "br"}:
                self.body_parts.append("\n")
            if tag == "div":
                self.content_depth -= 1
                if self.content_depth == 0:
                    self.body_parts.append("\n")


class _JwcNoticeDetailParser(HTMLParser):
    """Extract text and table rows from a public YNU teaching-office article."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.body_parts: list[str] = []
        self.capture_title = False
        self.body_depth = 0
        self.skip_depth = 0
        self.skip_tag: str | None = None
        self.table_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        if tag == "title":
            self.capture_title = True
        if tag == "div" and values.get("id") == "vsb_content" and not self.body_depth:
            self.body_depth = 1
            self.body_parts.append("\n")
            return
        if not self.body_depth or self.skip_depth:
            return
        if tag in {"script", "style"}:
            self.skip_depth = 1
            self.skip_tag = tag
            return
        if tag == "div":
            self.body_depth += 1
        if tag == "table":
            self.table_depth += 1
            self.body_parts.append("\n")
        if tag in {"p", "br", "h1", "h2", "h3", "h4", "h5", "li", "tr"} \
                and (tag != "p" or not self.table_depth):
            self.body_parts.append("\n")
        elif tag in {"td", "th"}:
            self.body_parts.append(" | ")

    def handle_data(self, data: str) -> None:
        if self.capture_title:
            self.title_parts.append(data)
        if self.body_depth and not self.skip_depth:
            self.body_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.capture_title = False
        if self.skip_depth:
            if tag == self.skip_tag:
                self.skip_depth = 0
                self.skip_tag = None
            return
        if not self.body_depth:
            return
        if tag in {"p", "br", "h1", "h2", "h3", "h4", "h5", "li", "tr"} \
                and (tag != "p" or not self.table_depth):
            self.body_parts.append("\n")
        elif tag in {"td", "th"}:
            self.body_parts.append(" | ")
        if tag == "table":
            self.table_depth = max(0, self.table_depth - 1)
        if tag == "div":
            self.body_depth -= 1


def _parse_published_date(text: str) -> date | None:
    match = re.search(r"(20\d{2})\s*[.年/-]\s*(\d{1,2})\s*[.月/-]\s*(\d{1,2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _infer_calendar_date(month: int, day: int, today: date) -> date:
    year = today.year
    if month - today.month >= 7:
        year -= 1
    elif today.month - month >= 7:
        year += 1
    return date(year, month, day)


def _parse_event_window(time_text: str, today: date) -> tuple[str | None, str | None]:
    from_now = re.search(
        r"(?:即日起|现在起)\s*(?:至|到|—|–|-|~|～)\s*"
        r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)",
        time_text,
    )
    if from_now:
        try:
            if from_now.group(1):
                end = date(
                    int(from_now.group(1)),
                    int(from_now.group(2)),
                    int(from_now.group(3)),
                )
            else:
                end = _infer_calendar_date(
                    int(from_now.group(2)), int(from_now.group(3)), today
                )
        except ValueError:
            return None, None
        start = today if today <= end else end
        return start.isoformat(), end.isoformat()

    explicit = re.search(
        r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)",
        time_text)
    if explicit:
        try:
            start = date(int(explicit.group(1)), int(explicit.group(2)),
                         int(explicit.group(3)))
        except ValueError:
            return None, None
        rest = time_text[explicit.end():]
        other = re.search(
            r"(?:至|到|—|–|-|~|～|和|、)\s*(?:(20\d{2})\s*年\s*)?"
            r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*(?:日|号)", rest)
        if other:
            end_year = int(other.group(1) or start.year)
            end_month = int(other.group(2) or start.month)
            try:
                end = date(end_year, end_month, int(other.group(3)))
            except ValueError:
                return None, None
            if end < start and not other.group(1):
                end = end.replace(year=end.year + 1)
            return start.isoformat(), end.isoformat()
        return start.isoformat(), start.isoformat()

    match = re.search(
        r"(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)"
        r"(?:\s*(?:至|到|—|–|-|~|～)\s*"
            r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*(?:日|号))?",
        time_text,
    )
    if not match:
        return None, None
    try:
        start = _infer_calendar_date(int(match.group(1)), int(match.group(2)), today)
    except ValueError:
        return None, None
    if not match.group(4):
        return start.isoformat(), start.isoformat() if "起" not in time_text else None
    end_month = int(match.group(3) or start.month)
    try:
        end = date(start.year, end_month, int(match.group(4)))
    except ValueError:
        return None, None
    if end < start:
        end = end.replace(year=end.year + 1)
    return start.isoformat(), end.isoformat()


def _notice_date_ranges(text: str, today: date) -> list[tuple[date, date]]:
    """Extract Chinese month/day ranges, including abbreviated range endpoints."""
    text = re.sub(r"(?<=\d)\s+(?=\d)", "", text)
    pattern = re.compile(
        r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)?"
        r"\s*(?:至|到|—|–|-|~|～)\s*"
        r"(?:(20\d{2})\s*年\s*)?(?:(\d{1,2})\s*月\s*)?"
        r"(\d{1,2})\s*(?:日|号)?"
    )
    ranges: list[tuple[date, date]] = []
    for match in pattern.finditer(text):
        start_year_text, start_month_text, start_day_text, end_year_text, end_month_text, end_day_text = match.groups()
        start_month = int(start_month_text)
        start_day = int(start_day_text)
        try:
            start_year = (int(start_year_text) if start_year_text
                          else _infer_calendar_date(start_month, start_day, today).year)
            start = date(start_year, start_month, start_day)
            end_year = int(end_year_text) if end_year_text else start.year
            end_month = int(end_month_text) if end_month_text else start.month
            end = date(end_year, end_month, int(end_day_text))
        except ValueError:
            continue
        if end < start and not end_year_text:
            end = end.replace(year=end.year + 1)
        ranges.append((start, end))
    return ranges


def _notice_dates(text: str, today: date) -> list[date]:
    """Extract explicit ISO or Chinese month/day dates from notice paragraphs."""
    text = re.sub(r"(?<=\d)\s+(?=\d)", "", text)
    found: set[date] = set()
    for range_start, range_end in _notice_date_ranges(text, today):
        found.update((range_start, range_end))
    for match in re.finditer(r"20\d{2}-\d{1,2}-\d{1,2}", text):
        try:
            found.add(date.fromisoformat(match.group(0)))
        except ValueError:
            continue

    prior_year: int | None = None
    for match in re.finditer(
            r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*"
            r"(\d{1,2})\s*(?:日|号)?", text):
        year_text, month_text, day_text = match.groups()
        month, day = int(month_text), int(day_text)
        if not 1 <= month <= 12:
            continue
        try:
            if year_text:
                year = int(year_text)
            else:
                year = prior_year or _infer_calendar_date(month, day, today).year
            parsed = date(year, month, day)
        except ValueError:
            continue
        found.add(parsed)
        if year_text:
            prior_year = year
    return sorted(found)


def _is_schedule_deadline(text: str) -> bool:
    """Exclude deadlines and administrative milestones from the contest schedule."""
    if re.search(
            r"20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*"
            r"(?:日|号)?\s*(?:之)?前",
            text):
        return True
    if re.search(
            r"截止|截至|报名|预约时间|推优时间|培训时间|公布时间|宣讲|"
            r"名单.{0,8}公布|公布.{0,8}(?:名单|结果)|"
            r"提交.{0,12}时间|时间.{0,12}提交|"
            r"(?:作品|材料|全文|报名表|文件|报告|PPT).{0,12}(?:提交|上传|报送)|"
            r"(?:提交|上传|报送).{0,12}(?:作品|材料|全文|报名表|文件|报告|PPT)",
            text):
        return True
    return False


def _clean_notice_text(value: str) -> str:
    """Undo spacing added between HTML spans while preserving readable text."""
    value = re.sub(r"\s+", " ", value).strip()
    value = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", value)
    value = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])", "", value)
    value = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", value)
    value = re.sub(r"(?<=\d)\s+(?=\d)", "", value)
    value = re.sub(r"\s+([，。；：！？、）】”])", r"\1", value)
    value = re.sub(r"([（【“])\s+", r"\1", value)
    return value


def _normalise_title(value: str) -> str:
    value = re.sub(r"^(?:【微信】|〖微信〗|\[微信\])\s*", "", value.strip())
    value = re.sub(r"20\d{2}[.年/-]\d{1,2}[.月/-]\d{1,2}日?", "", value)
    return re.sub(r"[\s\W_]+", "", value, flags=re.UNICODE).lower()


def _titles_match(left: str, right: str) -> bool:
    a, b = _normalise_title(left), _normalise_title(right)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    ratio = SequenceMatcher(None, a, b).ratio()
    longest = SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b)).size
    return ratio >= 0.58 or (longest >= 10 and longest / min(len(a), len(b)) >= 0.42)


def _activity_category(title: str, context: str = "") -> tuple[str, list[str]]:
    searchable = f"{title} {context}"
    groups = (
        ("学生组织招新", ("招新", "学生会招募", "社团招募", "组织招募")),
        ("竞赛", ("竞赛", "比赛", "大赛", "赛事", "挑战杯")),
        ("体育运动", ("运动会", "体育", "跑", "足球", "篮球", "排球", "健身", "超越赛")),
        ("创新创业", ("挑战杯", "创新", "创业", "科创")),
        ("学术讲座", ("讲座", "讲坛", "论坛", "学术", "沙龙", "分享会")),
        ("摄影", ("摄影", "摄像")),
        ("阅读文化", ("读书", "阅读", "书香", "图书")),
        ("文艺展演", ("艺术", "展览", "演出", "歌", "音乐", "舞")),
        ("文化体验", ("非遗", "文化节", "文化体验", "手作")),
        ("志愿服务", ("志愿", "公益", "支教")),
        ("就业实践", ("招聘会", "就业", "实习", "实践")),
    )
    tags = [category for category, words in groups
            if any(word in searchable for word in words)]
    if not tags:
        tags = ["校园活动"]
    return tags[0], tags


def _activity_format(title: str, time_text: str, location: str
                     ) -> tuple[str | None, str | None]:
    searchable = f"{title} {time_text} {location}"
    has_online, has_offline = "线上" in searchable, "线下" in searchable
    if has_online and has_offline:
        return "线上线下", "官网活动卡明示线上和线下形式"
    if has_online:
        return "线上", "官网活动卡明示线上形式"
    if has_offline:
        return "线下", "官网活动卡明示线下形式"
    return None, None


def _activity_time_slots(time_text: str, start_date: str | None,
                         end_date: str | None) -> list[str]:
    slots: list[str] = []
    explicit = [slot for slot in ("上午", "下午", "晚上", "夜间")
                if slot in time_text]
    slots.extend(explicit)
    clock_hours = [int(hour) for hour in re.findall(r"(?<!\d)(\d{1,2})[:：]\d{2}", time_text)
                   if int(hour) <= 23]
    if not explicit and clock_hours:
        hour = clock_hours[0]
        slots.append("上午" if hour < 12 else "下午" if hour < 18 else "晚上")
    # 只有明确的一日活动才推导周末属性；跨日活动不假设每天都举行。
    if start_date and end_date == start_date:
        event_date = date.fromisoformat(start_date)
        weekday_name = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")[
            event_date.weekday()]
        slots.append(weekday_name)
        if event_date.weekday() >= 5:
            slots.append("周末")
        else:
            slots.append("工作日")
    return list(dict.fromkeys(slots))


def _absolute(url: str, base: str) -> str:
    return urljoin(base, url.strip())


def _iter_index_link_pages(
        index_url: str, warnings: list[str], *, max_pages: int,
        stop_before: date | None = None
):
    """Follow visible pagination links within one known official index."""
    parsed_start = urlparse(index_url)
    page_prefix = parsed_start.path[:-4].rstrip("/") + "/"
    current_url = index_url
    visited: set[str] = set()
    for _ in range(max_pages):
        if current_url in visited:
            break
        visited.add(current_url)
        parser = _LinkParser()
        try:
            page_html = _fetch_html(current_url)
            parser.feed(page_html)
        except SourceSyncError as exc:
            warnings.append(str(exc))
            break
        links = parser.links
        yield current_url, links, page_html

        if stop_before is not None:
            article_dates: list[date] = []
            article_count = 0
            for link in links:
                full_url = _absolute(link["url"], current_url)
                parsed = urlparse(full_url)
                if (parsed.hostname == "mp.weixin.qq.com"
                        or (parsed.hostname == "www.ynu.edu.cn"
                            and "/info/" in parsed.path)):
                    article_count += 1
                    published = _parse_published_date(
                        f"{link['title']} {link['text']}")
                    if published:
                        article_dates.append(published)
            if (article_count and len(article_dates) == article_count
                    and max(article_dates) < stop_before):
                break

        next_link = next((link for link in links
                          if re.search(r"(?:下页|下一页|next)",
                                       link["title"] + link["text"], re.I)), None)
        if not next_link:
            break
        next_url = _absolute(next_link["url"], current_url)
        parsed_next = urlparse(next_url)
        if (parsed_next.scheme != "https"
                or parsed_next.hostname != parsed_start.hostname
                or not re.fullmatch(re.escape(page_prefix) + r"\d+\.htm",
                                    parsed_next.path)
                or parsed_next.query or parsed_next.fragment):
            break
        current_url = next_url


def _valid_source_url(url: str) -> bool:
    parsed = urlparse(url)
    allowed_hosts = OFFICIAL_SOURCE_HOSTS | JOBFAIR_ASSET_HOSTS | {
        "mp.weixin.qq.com", "mmbiz.qpic.cn",
    }
    return parsed.scheme == "https" and parsed.hostname in allowed_hosts


def _is_srees_activity_title(title: str) -> bool:
    include = ("讲座", "论坛", "沙龙", "活动", "迎新", "分享", "运动会", "比赛",
               "竞赛", "招新", "招募", "志愿", "演出", "展演", "实践", "招聘会",
               "宣讲", "研讨会", "交流会")
    exclude = ("喜报", "获奖名单", "拟聘", "拟录取", "公示")
    return (any(word in title for word in include)
            and not any(word in title for word in exclude))


def _parse_ynu_activity_article(item: dict[str, Any], today: date,
                                warnings: list[str]) -> dict[str, Any] | None:
    """从校级活动/讲座详情页表格补齐有明确标签的活动事实。"""
    url = str(item.get("source_url") or "")
    try:
        page_html = _fetch_html(url)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return None

    parser = _YnuActivityArticleParser()
    parser.feed(page_html)
    page_title = re.sub(r"\s*[-|｜]\s*云南大学(?:\s+YunnanUniversity)?\s*$", "",
                        re.sub(r"\s+", " ", " ".join(parser.title_parts))).strip()
    title = page_title or str(item.get("title") or "")
    body = re.sub(r"\s+", " ", " ".join(parser.body_parts)).strip()
    normalized_title = _normalise_title(title)
    if normalized_title and _normalise_title(body).startswith(normalized_title):
        for prefix_end in range(1, min(len(body), len(title) + 100) + 1):
            normalized_prefix = _normalise_title(body[:prefix_end])
            if normalized_prefix == normalized_title:
                body = body[prefix_end:].lstrip(" \u3000:：—-|")
                break

    table_fields: dict[str, str] = {}
    for row in parser.table_rows:
        for index in range(0, len(row) - 1, 2):
            label = row[index].rstrip("：: ").strip()
            value = row[index + 1].strip()
            if label and value:
                table_fields.setdefault(label, value)

    def field(*labels: str) -> str | None:
        return next((table_fields[label] for label in labels if table_fields.get(label)), None)

    time_text = field("讲座时间", "活动时间", "举办时间", "报告时间", "开展时间", "时间")
    location = field("讲座地点", "活动地点", "举办地点", "报告地点", "地点")
    speaker = field("讲师", "主讲人", "报告人", "主讲嘉宾", "演讲人")
    audience = field("活动对象", "参加对象", "面向对象", "参与对象")
    registration_method = field("报名方式", "参与方式", "参加方式")
    signup_deadline = field("报名截止时间", "报名截止", "截止时间", "截止日期")
    activity_format = field("活动形式", "活动方式", "讲座形式")

    start_date, end_date = _parse_event_window(time_text or body[:1200], today)
    published_match = re.search(r"id=[\"']author[\"'][^>]*>(.*?)</div>",
                                page_html, re.I | re.S)
    published_at = _parse_published_date(
        re.sub(r"<[^>]+>", " ", published_match.group(1)) if published_match else "")
    category, tags = _activity_category(title, body[:260])
    summary = body[:240].rstrip()
    if len(body) > len(summary):
        summary = summary.rsplit(" ", 1)[0].rstrip("，。；：") + "…"

    enriched = dict(item)
    if title:
        enriched["title"] = title
    if summary and not enriched.get("summary"):
        enriched["summary"] = summary
    if time_text:
        enriched["time_text"] = time_text
    if start_date:
        enriched["start_date"] = start_date
        enriched["end_date"] = end_date
        enriched["time_slots"] = _activity_time_slots(time_text or "", start_date, end_date)
    if location:
        enriched["location"] = location
        if "呈贡" in location:
            enriched["campus"] = "呈贡校区"
        elif "东陆" in location:
            enriched["campus"] = "东陆校区"
    if speaker:
        enriched["speaker"] = speaker
    if audience:
        enriched["audience"] = audience
    if registration_method:
        enriched["registration_method"] = registration_method
    if signup_deadline:
        enriched["signup_deadline"] = signup_deadline
    if activity_format:
        enriched["format"] = activity_format
    if published_at and not enriched.get("published_at"):
        enriched["published_at"] = published_at.isoformat()
    if category:
        enriched["category"] = category
        enriched["interests"] = tags
        enriched["tags"] = tags
    basis = dict(enriched.get("data_basis") or {})
    basis["article_details"] = "云南大学官网详情页正文及标注字段表格"
    if time_text:
        basis["time"] = f"详情页表格明确标注：{time_text}"
    if location:
        basis["location"] = f"详情页表格明确标注：{location}"
    if speaker:
        basis["speaker"] = f"详情页表格明确标注：{speaker}"
    if summary:
        basis["summary"] = "云南大学官网详情页正文"
    enriched["data_basis"] = basis
    return enriched


def _srees_labeled_fields(body: str) -> dict[str, str]:
    """Extract facts following explicit labels in a college activity notice."""
    labels = (
        "报告人简介", "报告摘要", "内容摘要", "活动主题", "报告题目",
        "报名方式", "报名办法", "活动对象", "参与对象", "参加对象",
        "报告地点", "活动地点", "举办地点", "报告时间", "活动时间",
        "讲座时间", "报告人", "主讲人", "演讲人", "主持人", "主办单位",
        "承办单位", "时间", "地点", "对象",
    )
    label_choices = "|".join(
        r"\s*".join(re.escape(character) for character in label)
        for label in sorted(labels, key=len, reverse=True))
    label_pattern = re.compile(
        rf"(?P<label>{label_choices})\s*[：:]\s*")
    matches = list(label_pattern.finditer(body))
    extracted: dict[str, str] = {}
    field_labels = {
        "报告时间": "time_text", "活动时间": "time_text", "讲座时间": "time_text",
        "时间": "time_text", "报告地点": "location", "活动地点": "location",
        "举办地点": "location", "地点": "location", "报告人": "speaker",
        "主讲人": "speaker", "演讲人": "speaker", "主持人": "speaker",
        "活动对象": "audience", "参与对象": "audience", "参加对象": "audience",
        "对象": "audience", "报名方式": "registration_method", "报名办法": "registration_method",
    }
    for index, match in enumerate(matches):
        label = re.sub(r"\s+", "", match.group("label"))
        key = field_labels.get(label)
        if not key or key in extracted:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        value = body[match.end():end].strip(" \u3000:：;；,，。|｜—-")
        if value:
            extracted[key] = value
    return extracted


def _parse_srees_article(url: str, discovery_url: str, today: date,
                         warnings: list[str]) -> dict[str, Any] | None:
    try:
        page_html = _fetch_html(url)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return None
    parser = _SreesArticleParser()
    parser.feed(page_html)
    title = re.sub(r"\s*[-|｜]\s*云南大学地球科学学院\s*$", "",
                   re.sub(r"\s+", " ", " ".join(parser.title_parts))).strip()
    body = re.sub(r"\s+", " ", " ".join(parser.body_parts)).strip()
    if not title:
        warnings.append(f"学院官网文章标题无法识别，已跳过：{url}")
        return None
    normalized_title = _normalise_title(title)
    for prefix_end in range(1, min(len(body), len(title) + 100) + 1):
        normalized_prefix = _normalise_title(body[:prefix_end])
        if normalized_prefix == normalized_title:
            body = body[prefix_end:].lstrip(" \u3000:：—-|")
            break
        if normalized_prefix and not normalized_title.startswith(normalized_prefix):
            break

    author_text = re.search(r"id=[\"']author[\"'][^>]*>(.*?)</div>",
                            page_html, re.I | re.S)
    published_at = _parse_published_date(
        re.sub(r"<[^>]+>", " ", author_text.group(1)) if author_text else "")
    first_paragraph = body[:1200]
    fields = _srees_labeled_fields(first_paragraph)
    time_text = fields.get("time_text", "")
    start_date, end_date = _parse_event_window(time_text, today)
    if not start_date:
        start_date, end_date = _parse_event_window(first_paragraph, today)
    if start_date and end_date:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        activity_status = (
            "ended" if end < today or (start == end and start < today)
            else "ongoing" if start <= today <= end
            else "planned")
    else:
        activity_status = "unknown"
    category, tags = _activity_category(title, body[:260])
    summary = body[:240].rstrip()
    if len(body) > len(summary):
        summary = summary.rsplit(" ", 1)[0].rstrip("，。；：") + "…"
    published_value = published_at.isoformat() if published_at else None
    return {
        "activity_id": f"ynu-srees-{_normalise_title(title)[:36]}",
        "source_id": f"ynu:srees:activity:{url}",
        "kind": "activity",
        "title": title,
        "summary": summary,
        "start_date": start_date,
        "end_date": end_date,
        "time_text": time_text,
        "time_slots": _activity_time_slots(time_text, start_date, end_date),
        "location": fields.get("location"),
        "campus": ("呈贡校区" if "呈贡校区" in body else
                   "东陆校区" if "东陆校区" in body else None),
        "category": category,
        "interests": tags,
        "tags": tags,
        "format": None,
        "level": None,
        "speaker": fields.get("speaker"),
        "audience": fields.get("audience"),
        "registration_method": fields.get("registration_method"),
        "activity_status": activity_status,
        "registration_status": "unknown",
        "registration_status_note": "学院官网报道未说明当前报名状态；请以活动原文或主办方通知为准。",
        "signup_deadline": None,
        "source_name": "云南大学地球科学学院官网",
        "source_url": url,
        "verification_url": url,
        "discovery_url": discovery_url,
        "published_at": published_value,
        "verified_at": today.isoformat(),
        "data_basis": {
            "title": "云南大学地球科学学院官网文章",
            "summary": ("学院官网文章正文开头" if summary
                        else "官网文章未提供可读正文文字"),
            "published_at": "官网文章发布日期",
            "event_date": "仅在文章正文明确标注时提取；不使用发布日期代替活动日期",
            **({"time": "文章中明确标注的报告/活动时间"} if time_text else {}),
            **({"location": "文章中明确标注的报告/活动地点"}
               if fields.get("location") else {}),
            **({"speaker": "文章中明确标注的报告人/主讲人"}
               if fields.get("speaker") else {}),
            **({"audience": "文章中明确标注的活动对象"}
               if fields.get("audience") else {}),
        },
    }


def _parse_srees_activities(today: date, warnings: list[str]
                             ) -> list[dict[str, Any]]:
    candidates: dict[str, str] = {
        url: SREES_HOME_URL for url in SREES_CURATED_ACTIVITY_URLS
    }
    for page_url, links, _page_html in _iter_index_link_pages(
            SREES_ACTIVITY_INDEX_URL, warnings, max_pages=MAX_SREES_INDEX_PAGES):
        for link in links:
            url = _absolute(link["url"], page_url)
            parsed = urlparse(url)
            if (parsed.hostname != "www.srees.ynu.edu.cn"
                    or not re.fullmatch(r"/info/\d+/\d+\.htm", parsed.path)
                    or parsed.query or parsed.fragment):
                continue
            title = re.sub(r"\s+", " ", link["title"] or link["text"]).strip()
            if _is_srees_activity_title(title):
                candidates.setdefault(url, page_url)
    selected = list(candidates.items())[:MAX_SREES_ARTICLE_DETAILS]
    if not selected:
        return []

    results: dict[str, dict[str, Any] | None] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_parse_srees_article, url, index_url, today, warnings): url
            for url, index_url in selected
        }
        for future in as_completed(futures):
            url = futures[future]
            try:
                results[url] = future.result()
            except Exception as exc:  # keep one malformed article from aborting the sync
                warnings.append(f"读取学院官网文章失败：{type(exc).__name__}")
                results[url] = None
    return [results[url] for url, _index_url in selected if results.get(url)]


def _parse_competition_notice_article(notice: dict[str, str], today: date,
                                     warnings: list[str], *,
                                     include_archive: bool = False
                                     ) -> dict[str, Any] | None:
    """Extract current registration and dated stages from one official contest notice."""
    source_url = _absolute(notice["url"], COMPETITION_NOTICE_INDEX_URL)
    try:
        page_html = _fetch_html(source_url)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return None

    parser = _CompetitionNoticeDetailParser()
    parser.feed(page_html)
    title = re.sub(r"\s+", " ", " ".join(parser.title_parts)).strip()
    if not title:
        title = notice.get("title", "").strip()
    body_text = " ".join(parser.body_parts)
    paragraphs = []
    for value in re.split(r"\n+", body_text):
        cleaned = _clean_notice_text(value)
        if cleaned:
            paragraphs.append(cleaned)
    if not paragraphs:
        warnings.append(f"竞赛通知正文无法识别，已跳过：{source_url}")
        return None

    published_at = (_parse_published_date(" ".join(parser.date_parts))
                    or _parse_published_date(notice.get("published_at", "")))
    published_value = published_at.isoformat() if published_at else None
    date_reference = published_at if include_archive and published_at else today
    registration_context_labels: dict[str, str] = {}
    registration_headings = {
        "网上报名", "线上报名", "在线报名", "现场缴费", "报名时间",
        "报名方式", "报名安排",
    }
    for index, paragraph in enumerate(paragraphs[:-1]):
        heading = re.sub(
            r"^[（(]?[一二三四五六七八九十\d]+[）)]?[、.．]?\s*", "", paragraph
        ).strip("：: ")
        if heading not in registration_headings:
            continue
        following = paragraphs[index + 1]
        if _notice_dates(following, date_reference):
            registration_context_labels[following] = "报名时间与方式"
    registration_lines = list(dict.fromkeys([
        *(paragraph for paragraph in paragraphs if "报名" in paragraph),
        *registration_context_labels,
    ]))
    dated_registration_lines = [
        (paragraph, _notice_dates(paragraph, date_reference))
        for paragraph in registration_lines
    ]
    dated_registration_lines = [(paragraph, dates)
                                for paragraph, dates in dated_registration_lines if dates]
    registration_open = any(max(dates) >= today
                            for _paragraph, dates in dated_registration_lines)
    registration_closed = bool(dated_registration_lines) and not registration_open

    registration_starts: set[str] = set()
    registration_deadlines: set[str] = set()
    for paragraph, dates in dated_registration_lines:
        if "报名时间" in paragraph and re.search(r"(?:至|到|—|–|-|~|～)", paragraph):
            start_text, end_text = _parse_event_window(paragraph, date_reference)
            if start_text and end_text:
                registration_starts.add(start_text)
                registration_deadlines.add(end_text)
                continue
        date_ranges = _notice_date_ranges(paragraph, date_reference)
        if date_ranges:
            registration_deadlines.update(end.isoformat() for _start, end in date_ranges)
        else:
            registration_deadlines.update(item.isoformat() for item in dates)

    detail_pattern = re.compile(
        r"报名|截止|参赛对象|参赛条件|参赛方式|赛项|赛事安排|赛程|时间|知识赛|"
        r"实践赛|校内宣讲|奖项|奖励|联系方式|组队|竞赛形式"
    )
    relevant_paragraphs = [paragraph for paragraph in paragraphs
                           if len(paragraph) >= 20 and (
                               detail_pattern.search(paragraph)
                               or paragraph in registration_context_labels
                           )]
    activity_details: list[dict[str, str]] = []
    detail_limit = 16 if include_archive else 32
    detail_text_limit = 360 if include_archive else 700
    for paragraph in relevant_paragraphs[:detail_limit]:
        if paragraph in registration_context_labels:
            label = registration_context_labels[paragraph]
        elif any(term in paragraph for term in
               ("报名时间", "报名截止", "截止时间", "报名方式", "报名网址")):
            label = "报名时间与方式"
        elif ("参赛对象" in paragraph or "参赛条件" in paragraph
              or ("全日制" in paragraph and "报名" in paragraph)):
            label = "参赛对象"
        elif "面向" in paragraph:
            label = "赛事说明"
        elif "赛项" in paragraph:
            label = "赛项安排"
        elif "宣讲会" in paragraph:
            label = "校内宣讲会"
        elif "奖项" in paragraph or "奖励" in paragraph:
            label = "奖项"
        elif "联系方式" in paragraph:
            label = "联系方式"
        elif "组队" in paragraph or "参赛方式" in paragraph:
            label = "参赛方式"
        elif "报名" in paragraph:
            label = "赛事说明"
        else:
            label = "赛程与竞赛安排"
        activity_details.append({"label": label, "value": paragraph[:detail_text_limit]})

    schedule_keywords = (
        "比赛时间", "竞赛时间", "赛事时间", "赛程", "初赛", "复赛", "决赛",
        "知识赛", "实践赛校赛", "校赛时间", "选拔时间", "评审时间",
        "比赛日期",
    )
    detail_schedule_lines = [detail["value"] for detail in activity_details
                             if detail.get("label") in
                             {"赛程与竞赛安排"}
                             and not _is_schedule_deadline(detail.get("value", ""))]
    schedule_lines = list(dict.fromkeys([
        *(paragraph for paragraph in paragraphs
          if any(keyword in paragraph for keyword in schedule_keywords)
          and not _is_schedule_deadline(paragraph)),
        *detail_schedule_lines,
    ]))
    schedule_dates = sorted({
        event_date for paragraph in schedule_lines
        for event_date in _notice_dates(paragraph, date_reference)
    })
    future_schedule_dates = sorted({
        event_date for event_date in schedule_dates
        if event_date >= today
    })
    has_future_event = bool(future_schedule_dates)
    if not include_archive and not registration_open and not has_future_event:
        return None

    # Keep a single exact upcoming contest-stage date. Multi-stage schedules remain
    # itemized in activity_details instead of being flattened into one date range.
    start_date = end_date = None
    time_text = ""
    exact_event_dates: list[tuple[date, str]] = []
    for paragraph in schedule_lines:
        explicit_schedule_time = re.search(
                r"(?:(?:比赛|竞赛|赛事|初赛|复赛|决赛|知识赛|校赛)时间"
                r"|(?:校内)?选拔时间|评审时间)"
                r"\s*(?:为|是|[:：])", paragraph)
        structured_schedule_time = (
            paragraph in detail_schedule_lines
            and re.search(r"(?<!报名)时间\s*[:：]", paragraph)
        )
        if (not (explicit_schedule_time or structured_schedule_time)
                or re.search(r"之前|以内|截止|截至|具体时间.*待", paragraph)
                or _is_schedule_deadline(paragraph)):
            continue
        date_values = _notice_dates(paragraph, date_reference)
        if len(date_values) == 1 and (include_archive or date_values[0] >= today):
            exact_event_dates.append((date_values[0], paragraph))
    if len(exact_event_dates) == 1:
        event_date, time_text = exact_event_dates[0]
        start_date = end_date = event_date.isoformat()

    if registration_open:
        registration_status = "open"
        registration_status_note = (
            "官方通知正文列有尚未截止的报名窗口；多赛项或多组别的截止日期可能不同，"
            "请查看详情中的原文安排。"
        )
    elif registration_closed:
        registration_status = "closed"
        registration_status_note = (
            "官方通知列出的报名日期均已过去；后续赛程是否仍可参加，以主办方更新为准。"
        )
    else:
        registration_status = "unknown"
        registration_status_note = "官方通知未提供可确认的当前报名截止日期。"

    activity_status = None
    if include_archive:
        if not schedule_dates:
            activity_status = "unknown"
        elif today in schedule_dates or min(schedule_dates) <= today <= max(schedule_dates):
            activity_status = "ongoing"
        elif max(schedule_dates) < today:
            activity_status = "ended"
        else:
            activity_status = "planned"

    audience_line = None
    for index, paragraph in enumerate(paragraphs[:-1]):
        heading = re.sub(
            r"^[（(]?[一二三四五六七八九十\d]+[）)]?[、.．]?\s*",
            "", paragraph,
        ).strip("：: ")
        if heading in {"参赛对象", "参赛资格"}:
            audience_line = paragraphs[index + 1]
            break
    if not audience_line:
        audience_line = next((paragraph for paragraph in paragraphs
                              if ("参赛对象" in paragraph
                                  and any(term in paragraph for term in
                                          ("须", "应", "可报名", "全日制", "在校", "在岗")))
                              or ("参赛条件" in paragraph and "全日制" in paragraph)
                              or ("均可报名" in paragraph
                                  and any(term in paragraph for term in
                                          ("全日制", "本科生", "研究生")))
                              or ("参赛选手" in paragraph and "须" in paragraph)), None)
    registration_method = next((paragraph for paragraph in paragraphs
                                if (paragraph in registration_context_labels
                                    and len(paragraph) >= 20)
                                or ("报名方式" in paragraph and len(paragraph) >= 20)
                                or ("报名网址" in paragraph
                                    and any(term in paragraph for term in
                                            ("通过", "官网", "链接")))), None)
    if not registration_method:
        registration_method = next((paragraph for paragraph in paragraphs
                                    if "完成报名" in paragraph and
                                    any(term in paragraph for term in ("官网", "网址", "线上"))), None)
    summary = next((paragraph for paragraph in paragraphs
                    if len(paragraph) >= 50 and not re.match(r"^[一二三四五六七八九十]+[、.．]", paragraph)),
                   paragraphs[0])
    summary = _clean_notice_text(re.split(r"(?<=[。！？])", summary, maxsplit=1)[0])
    category, tags = _activity_category(title, summary)
    activity_id_suffix = urlparse(source_url).path.rsplit("/", 1)[-1]

    return {
        "activity_id": f"ynu-xkjs-{activity_id_suffix}",
        "source_id": f"ynu:xkjs:notice:{source_url}",
        "kind": "activity",
        "title": title,
        "summary": summary[:240].rstrip(),
        "start_date": start_date,
        "end_date": end_date,
        "time_text": time_text,
        "time_slots": _activity_time_slots(time_text, start_date, end_date),
        "location": None,
        "campus": None,
        "category": category,
        "interests": tags,
        "tags": tags,
        "format": None,
        "level": None,
        "registration_status": registration_status,
        "registration_status_note": registration_status_note,
        **({"activity_status": activity_status} if include_archive else {}),
        "signup_start_date": (next(iter(registration_starts))
                              if len(registration_starts) == 1 else None),
        "signup_deadline": (next(iter(registration_deadlines))
                            if len(registration_deadlines) == 1 else None),
        "source_name": "云南大学学科竞赛管理系统（官方通知）",
        "source_url": source_url,
        "verification_url": source_url,
        "discovery_url": COMPETITION_NOTICE_INDEX_URL,
        "published_at": published_value,
        "verified_at": today.isoformat(),
        "audience": audience_line,
        "registration_method": registration_method,
        "activity_details": activity_details,
        "data_basis": {
            "title": "云南大学学科竞赛管理系统通知公告详情页",
            "published_at": "官方通知详情页发布日期",
            "body_fields_verified": True,
            "event_details": "公告正文可见文字已直接读取；多赛项日期按原文分项保存。",
            "unverified_fields": "公告中的图片或需登录下载的附件未解析；相关细节不据此推断。",
            **({"archive_scope": "官方公告历史归档；年略日期按公告发布日期解释。"}
               if include_archive else {}),
        },
    }


def _parse_competition_notices(today: date, warnings: list[str], *,
                               include_archive: bool = False,
                               index_stats: dict[str, int] | None = None
                               ) -> list[dict[str, Any]]:
    """从学校学科竞赛系统读取近期公告并保留仍开放报名/后续赛程的赛事。"""
    cutoff = today - timedelta(days=COMPETITION_NOTICE_LOOKBACK_DAYS)
    notices: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    pages_checked = 0
    pages_with_results = 0
    pagination_finished = False
    for page_index in range(1, MAX_COMPETITION_NOTICE_INDEX_PAGES + 1):
        pages_checked = page_index
        page_url = (COMPETITION_NOTICE_INDEX_URL if page_index == 1 else
                    COMPETITION_NOTICE_PAGE_URL_TEMPLATE.format(page=page_index))
        parser = _CompetitionNoticeIndexParser()
        try:
            parser.feed(_fetch_html(page_url))
        except SourceSyncError as exc:
            warnings.append(str(exc))
            pagination_finished = True
            if page_index == 1:
                if index_stats is not None:
                    index_stats.update({"index_pages": 0,
                                        "index_pages_checked": pages_checked,
                                        "indexed_notices": 0})
                return []
            break
        if not parser.notices:
            if page_index == 1:
                warnings.append("云南大学学科竞赛管理系统公告列表结构无法识别。")
            pagination_finished = True
            break
        pages_with_results += 1

        page_dates: list[date] = []
        for notice in parser.notices:
            absolute_url = _absolute(notice["url"], page_url)
            if absolute_url not in seen_urls:
                notice["url"] = absolute_url
                notices.append(notice)
                seen_urls.add(absolute_url)
            if notice.get("published_at"):
                page_dates.append(date.fromisoformat(notice["published_at"]))
        # The official list is ordered newest first; once its last dated row
        # falls outside the window, later pages cannot add recent notices.
        if (not include_archive and page_dates
                and page_dates[-1] < cutoff):
            pagination_finished = True
            break

    if index_stats is not None:
        index_stats.update({"index_pages": pages_with_results,
                            "index_pages_checked": pages_checked,
                            "indexed_notices": len(notices)})
    if (include_archive and pages_with_results >= MAX_COMPETITION_NOTICE_INDEX_PAGES
            and not pagination_finished):
        warnings.append(
            "竞赛公告索引达到分页读取上限，历史档案可能未覆盖全部公告。"
        )
    selected = (notices if include_archive else [
        notice for notice in notices
        if notice.get("published_at")
        and cutoff <= date.fromisoformat(notice["published_at"]) <= today
    ][:MAX_COMPETITION_NOTICE_DETAILS])
    if index_stats is not None:
        index_stats["selected_notices"] = len(selected)
    if not selected:
        return []

    results: dict[str, dict[str, Any] | None] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(
                _parse_competition_notice_article, notice, today, warnings,
                include_archive=include_archive):
                notice["url"]
            for notice in selected
        }
        for future in as_completed(futures):
            url = futures[future]
            try:
                results[url] = future.result()
            except Exception as exc:  # one malformed notice must not abort the activity sync
                warnings.append(
                    f"读取学科竞赛系统通知失败：{type(exc).__name__}（{url}）"
                )
                results[url] = None
    return [results[notice["url"]] for notice in selected
            if results.get(notice["url"])]


def _is_jwc_competition_title(title: str) -> bool:
    include = ("竞赛", "大赛", "比赛", "赛事")
    exclude = ("获奖名单", "名单公示", "获奖公示", "获奖结果", "获奖通知",
               "拟获奖", "获奖公告", "结题验收")
    return (any(word in title for word in include)
            and not any(word in title for word in exclude))


def _jwc_notice_sections(lines: list[str]) -> list[dict[str, Any]]:
    """Group article lines by numbered headings, retaining stage context."""
    heading_pattern = re.compile(
        r"^(?:[（(][一二三四五六七八九十\d]+[）)]|"
        r"[一二三四五六七八九十\d]+[、.．])\s*(.{2,90})$"
    )
    sections: list[dict[str, Any]] = [{"heading": "", "lines": []}]
    for line in lines:
        match = heading_pattern.match(line)
        if match and len(line) <= 100:
            sections.append({"heading": match.group(1).strip(" ：:。"), "lines": []})
        else:
            sections[-1]["lines"].append(line)
    return sections


def _jwc_join_table_rows(lines: list[str], today: date) -> list[str]:
    """Join label and date cells when the public CMS renders them on separate rows."""
    values: list[tuple[str, bool]] = []
    for line in lines:
        match = re.fullmatch(r"\|\s*(.*?)\s*\|", line)
        values.append((match.group(1).strip() if match else line, bool(match)))
    joined: list[str] = []
    index = 0
    while index < len(values):
        current, current_is_table = values[index]
        next_value, next_is_table = (values[index + 1]
                                     if index + 1 < len(values) else ("", False))
        if (current_is_table and next_is_table
                and not _notice_dates(current, today)
                and _notice_dates(next_value, today)
                and len(current) <= 80):
            joined.append(f"{current}：{next_value}")
            index += 2
        else:
            joined.append(current)
            index += 1
    return joined


def _jwc_schedule_windows(lines: list[str], heading: str,
                          today: date) -> tuple[list[tuple[date, date, str]], list[str]]:
    """Keep dated activity stages and discard registration/administrative dates."""
    stage_pattern = re.compile(
        r"赛程|比赛|竞赛|赛项|赛事|活动|体验|初赛|预选赛|复赛|省赛|决赛|现场赛"
    )
    is_stage_section = bool(stage_pattern.search(heading))
    windows: list[tuple[date, date, str]] = []
    schedule_lines: list[str] = []
    for line in lines:
        # "根据报名情况安排" describes a stage, while a signup deadline is
        # administrative. Keep those meanings separate for this source.
        if re.search(
                r"报名时间|报名截止|截止时间|截止日期|截止.{0,8}报名|"
                r"报名.{0,8}(?:截止|截至)|预约时间|推优时间|培训时间|"
                r"公布时间|宣讲|材料.{0,8}(?:提交|上传|报送)|"
                r"(?:提交|上传|报送).{0,8}材料|"
                r"20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*"
                r"(?:日|号)?\s*(?:之)?前",
                line):
            continue
        if not is_stage_section and not stage_pattern.search(line):
            continue
        start_text, end_text = _parse_event_window(line, today)
        if not start_text or not end_text:
            dates = _notice_dates(line, today)
            dates = [value for value in dates if value >= today]
            for value in dates:
                windows.append((value, value, line))
            if dates:
                schedule_lines.append(line)
            continue
        start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        if end < today:
            continue
        windows.append((start, end, line))
        schedule_lines.append(line)
    return windows, list(dict.fromkeys(schedule_lines))


def _jwc_time_slots(time_text: str, start_date: str | None,
                    end_date: str | None) -> list[str]:
    slots = [slot for slot in ("上午", "下午", "晚上", "夜间") if slot in time_text]
    for hour_text in re.findall(r"(?<!\d)(\d{1,2})[:：]\d{2}", time_text):
        hour = int(hour_text)
        if hour > 23:
            continue
        slot = "上午" if hour < 12 else "下午" if hour < 18 else "晚上"
        if slot not in slots:
            slots.append(slot)
    if start_date and end_date == start_date:
        event_date = date.fromisoformat(start_date)
        weekday = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")[
            event_date.weekday()
        ]
        slots.append(weekday)
        slots.append("周末" if event_date.weekday() >= 5 else "工作日")
    return list(dict.fromkeys(slots))


def _parse_jwc_competition_article(notice: dict[str, str], today: date,
                                   warnings: list[str]
                                   ) -> list[dict[str, Any]]:
    """Extract future contest stages from one official undergraduate-office notice."""
    source_url = notice["url"]
    try:
        page_html = _fetch_html(source_url)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return []

    parser = _JwcNoticeDetailParser()
    parser.feed(page_html)
    title = re.sub(
        r"\s*[-|｜]\s*云南大学本科生院\s*$", "",
        re.sub(r"\s+", " ", " ".join(parser.title_parts)),
    ).strip() or notice.get("title", "").strip()
    lines = [
        _clean_notice_text(value)
        for value in re.split(r"\n+", "".join(parser.body_parts))
        if _clean_notice_text(value)
    ]
    lines = _jwc_join_table_rows(lines, today)
    if not lines:
        warnings.append(f"本科生院竞赛通知正文无法识别，已跳过：{source_url}")
        return []

    published_match = re.search(
        r"发布时间\s*[：:]\s*([^<]+)", page_html, re.I | re.S
    )
    published_at = _parse_published_date(
        re.sub(r"<[^>]+>", " ", published_match.group(1))
        if published_match else ""
    ) or _parse_published_date(notice.get("published_at", ""))

    registration_lines = [
        line for line in lines
        if re.search(r"报名时间|报名截止|报名通道|报名开启|报名开始|截止.{0,8}报名|"
                     r"报名.{0,8}(?:截止|截至)", line)
    ]
    registration_dates = [
        parsed for line in registration_lines
        for parsed in _notice_dates(line, today)
    ]
    group_deadlines: dict[str, str] = {}
    group_pattern = re.compile(r"本科生组|本科组|研究生组|在华留学生组")
    for line in registration_lines:
        matches = list(group_pattern.finditer(line))
        for index, match in enumerate(matches):
            group = ("本科组" if match.group(0) in {"本科生组", "本科组"}
                     else match.group(0))
            end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
            dates = _notice_dates(line[match.start():end], today)
            if dates:
                group_deadlines[group] = max(dates).isoformat()

    unique_registration_deadlines = set(group_deadlines.values())
    signup_deadline = (
        next(iter(unique_registration_deadlines))
        if len(unique_registration_deadlines) == 1 else
        max(registration_dates).isoformat() if registration_dates and not group_deadlines
        else None
    )
    registration_start = None
    for line in registration_lines:
        dates = _notice_dates(line, today)
        if len(dates) >= 2 and re.search(r"报名时间|报名通道.{0,40}(?:开启|开始)", line):
            registration_start = min(dates).isoformat()
            if not group_deadlines:
                signup_deadline = max(dates).isoformat()
            break
        if "报名时间" in line:
            start_text, end_text = _parse_event_window(line, today)
            if start_text and end_text and start_text != end_text:
                registration_start = start_text
                signup_deadline = end_text
                break
    if group_deadlines and signup_deadline is None:
        registration_status = (
            "open" if any(date.fromisoformat(value) >= today
                          for value in group_deadlines.values()) else "closed"
        )
        registration_note = "官方通知按参赛组别设置不同截止日期：" + "；".join(
            f"{group}{deadline}" for group, deadline in group_deadlines.items()
        ) + "。"
    elif signup_deadline:
        registration_status = (
            "open" if date.fromisoformat(signup_deadline) >= today else "closed"
        )
        deadline_time = next((match.group(1) for line in registration_lines
                              for match in [re.search(
                                  r"(?:截止|截至)[^。；;]{0,50}?"
                                  r"(24[:：]00|\d{1,2}[:：]\d{2})", line)]
                              if match), None)
        deadline_time_text = f" {deadline_time}" if deadline_time else ""
        registration_note = (
            f"官方通知写明报名截止时间为{signup_deadline}{deadline_time_text}。"
            if deadline_time else
            f"官方通知写明报名截止日期为{signup_deadline}；具体截止时刻以原文为准。"
        )
    else:
        registration_status = "unknown"
        registration_note = "官方通知未提供可确认的报名截止日期。"
    registration_method = next((
        line for line in registration_lines
        if any(term in line for term in
               ("大赛平台", "校内参赛登记", "报名方式", "报名网址"))
    ), None)
    if not registration_method:
        registration_method = next((
            line for line in lines
            if "报名" in line and any(term in line for term in
                                     ("登录", "本人报名", "完成报名", "报名方式", "网址"))
        ), None)
    all_registration_method_lines = list(dict.fromkeys(
        line for line in lines
        if any(term in line for term in (
            "登录大赛平台", "校内参赛登记", "www.mooctest.net", "竞赛官网",
            "参赛报名须知完成报名", "采用腾讯自研赛事平台",
        ))
    ))
    special_platform_line = next((
        line for line in all_registration_method_lines
        if "采用腾讯自研赛事平台" in line
    ), None)
    registration_method_lines = [line for line in all_registration_method_lines
                                 if line != special_platform_line]
    if registration_method_lines:
        registration_method = "；".join(registration_method_lines)

    audience = None
    for index, line in enumerate(lines):
        if re.fullmatch(r"(?:参赛对象|参赛资格|竞赛对象)[：: ]*", line):
            audience = next((value for value in lines[index + 1:index + 4]
                             if value and not re.match(r"^[一二三四五六七八九十\d]+[、.．]", value)),
                            None)
            if audience:
                break
        if "我校符合条件的在校学生" in line:
            audience = line
            break

    sections = _jwc_notice_sections(lines)
    future_stages: list[dict[str, Any]] = []
    for section in sections:
        heading = str(section["heading"])
        windows, schedule_lines = _jwc_schedule_windows(
            section["lines"], heading, today
        )
        if not windows:
            continue
        if not heading:
            heading = "赛事安排"
        occurrence_dates: set[str] = set()
        for start, end, _line in windows:
            if (end - start).days <= 45:
                cursor = max(start, today)
                while cursor <= end:
                    occurrence_dates.add(cursor.isoformat())
                    cursor += timedelta(days=1)
            else:
                occurrence_dates.update(
                    value.isoformat() for value in (start, end) if value >= today
                )
        start_date = min(start for start, _end, _line in windows).isoformat()
        end_date = max(end for _start, end, _line in windows).isoformat()
        stage_audience = audience
        stage_signup_deadline = signup_deadline
        stage_registration_start = registration_start
        stage_registration_status = registration_status
        stage_registration_note = registration_note
        stage_registration_method = registration_method
        stage_method_lines = list(registration_method_lines)
        section_text = " ".join(section["lines"])
        if group_deadlines:
            relevant_group = None
            if "本科生组" in section_text or "本科组" in section_text:
                relevant_group = "本科组"
            elif "研究生组" in section_text:
                relevant_group = "研究生组"
            elif "在华留学生组" in section_text:
                relevant_group = "在华留学生组"
            if relevant_group in group_deadlines:
                stage_signup_deadline = group_deadlines[relevant_group]
                stage_registration_start = None
                stage_registration_status = (
                    "open" if date.fromisoformat(stage_signup_deadline) >= today
                    else "closed"
                )
                stage_registration_note = (
                    f"官方通知写明{relevant_group}报名截止日期为"
                    f"{stage_signup_deadline}；具体截止时刻以原文为准。"
                )
                if "知识赛" in heading:
                    stage_audience = "本科生组参赛学生；完成报名后须通过知识赛方可参加实践赛。"
            else:
                stage_signup_deadline = None
                stage_registration_start = None
                stage_registration_note = registration_note

        qualification_lines = [
            line for line in lines
            if "晋级省赛名额" in line or "晋级全国总决赛" in line
        ]
        if heading == "省赛":
            qualification_lines = [line for line in qualification_lines
                                   if "晋级省赛名额" in line]
        elif heading == "全国总决赛":
            qualification_lines = [
                line for line in qualification_lines
                if "晋级全国总决赛" in line or "前150" in line
            ]
        qualifying_only_stage = (
            heading in {"省赛", "全国总决赛"} and bool(qualification_lines)
        )
        if qualifying_only_stage:
            stage_signup_deadline = None
            stage_registration_start = None
            stage_registration_status = "unknown"
            stage_registration_note = (
                "此阶段只面向达到通知晋级条件的选手；原文未说明本阶段另行报名，"
                "前期报名截止日期不适用于此阶段。"
            )
            stage_registration_method = None
            if heading == "省赛":
                stage_audience = (
                    "传统赛项中通过预选赛晋级的参赛选手；名额按原文各赛项比例和校内上限执行。"
                )
            else:
                stage_audience = (
                    "达到对应赛项晋级条件的选手；微信小微AI助手评测专项赛综合成绩前150名且通过资格复核者可晋级。"
                )
        stage_info_lines = [
            line for line in section["lines"]
            if re.search(r"^(?:形式|方式|地点|比赛地点|竞赛地点)\s*[：:]", line)
            or any(term in line for term in ("线上", "线下", "现场比赛", "现场形式"))
        ]
        stage_text = "；".join(dict.fromkeys(schedule_lines + stage_info_lines))
        if "微信小微AI助手评测专项赛" in heading:
            if special_platform_line:
                stage_method_lines.append(special_platform_line)
                stage_registration_method = "；".join(dict.fromkeys(
                    value for value in (registration_method, special_platform_line)
                    if value
                ))
        has_online = any(term in stage_text for term in ("线上", "互联网比赛"))
        has_offline = any(term in stage_text for term in ("线下", "现场比赛", "现场形式"))
        if "线上或线下" in stage_text or (has_online and has_offline):
            event_format = None
        elif has_online:
            event_format = "线上"
        elif has_offline:
            event_format = "线下"
        else:
            event_format = None

        location = None
        for line in section["lines"]:
            match = re.search(
                r"(?:比赛|竞赛|活动)?(?:地点|场地)\s*(?:为|是|[：:])\s*([^。；;]+)",
                line,
            )
            if match and not any(term in match.group(1) for term in ("后续公布", "另行通知")):
                location = match.group(1).strip()
                break
        if not location and event_format == "线上":
            location = ("全国统一线上比赛，不限制比赛地点"
                        if "不限制比赛地点" in stage_text else "线上参赛")

        category, tags = _activity_category(f"{title} {heading}", stage_text)
        normalized_stage = _normalise_title(heading)[:24] or "stage"
        article_id = urlparse(source_url).path.rsplit("/", 1)[-1].removesuffix(".htm")
        stage_activity_status = (
            "ongoing" if min(start for start, _end, _line in windows) <= today
            <= max(end for _start, end, _line in windows) else "planned"
        )
        details = [
            {"label": "阶段安排", "value": line[:700]}
            for line in list(dict.fromkeys(schedule_lines + stage_info_lines))[:12]
        ]
        if qualifying_only_stage:
            details.extend({"label": "晋级条件", "value": line[:700]}
                           for line in qualification_lines[:4])
        if not qualifying_only_stage:
            details.extend({"label": "报名方式", "value": line[:700]}
                           for line in stage_method_lines[:4])
        details.extend({
            "label": "后续阶段日期待定",
            "value": line[:700],
        } for line in lines if re.search(
            r"20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*"
            r"(?:日|号)?\s*(?:之)?前.*(?:具体安排|另行通知|待后续)", line
        ))
        future_stages.append({
            "activity_id": f"ynu-jwc-{article_id}-{normalized_stage}",
            "source_id": f"ynu:jwc:practice:{source_url}:{normalized_stage}",
            "kind": "activity",
            "title": f"{title}—{heading}",
            "summary": next((line[:240] for line in section["lines"]
                             if len(line) >= 30 and line not in schedule_lines),
                            f"{title}（{heading}）"),
            "start_date": start_date,
            "end_date": end_date,
            "occurrence_dates": sorted(occurrence_dates),
            "time_text": stage_text[:1200],
            "time_slots": _jwc_time_slots(stage_text, start_date, end_date),
            "location": location,
            "campus": None,
            "category": category,
            "interests": tags,
            "tags": tags,
            "format": event_format,
            "level": None,
            "registration_status": stage_registration_status,
            "registration_status_note": stage_registration_note,
            "activity_status": stage_activity_status,
            "signup_start_date": stage_registration_start,
            "signup_deadline": stage_signup_deadline,
            "source_name": "云南大学本科生院（实践教学科）官方通知",
            "source_url": source_url,
            "verification_url": source_url,
            "discovery_url": JWC_PRACTICE_INDEX_URL,
            "published_at": published_at.isoformat() if published_at else None,
            "verified_at": today.isoformat(),
            "audience": stage_audience,
            "registration_method": stage_registration_method,
            "activity_details": details,
            "data_basis": {
                "title": "云南大学本科生院实践教学科通知详情页",
                "published_at": "详情页发布日期；未以发布日期代替活动日期",
                "body_fields_verified": True,
                "event_details": "按官网编号标题分节提取未来赛程；不同阶段分别建条目。",
                "unverified_fields": "通知附件未解析；省赛具体形式和地点若原文未定则保持空缺。",
            },
        })
    return future_stages


def _parse_jwc_practice_notices(today: date, warnings: list[str]
                                ) -> list[dict[str, Any]]:
    """Read only the current official page of recent practice-teaching notices."""
    parser = _LinkParser()
    try:
        parser.feed(_fetch_html(JWC_PRACTICE_INDEX_URL))
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return []
    notices: list[dict[str, str]] = []
    seen: set[str] = set()
    for link in parser.links:
        url = _absolute(link["url"], JWC_PRACTICE_INDEX_URL)
        parsed = urlparse(url)
        title = re.sub(r"\s+", " ", link.get("title") or link.get("text") or "").strip()
        if (parsed.hostname != "jwc.ynu.edu.cn"
                or not re.fullmatch(r"/info/\d+/\d+\.htm", parsed.path)
                or parsed.query or parsed.fragment or url in seen
                or not _is_jwc_competition_title(title)):
            continue
        seen.add(url)
        notices.append({"title": title, "url": url,
                        "published_at": _parse_published_date(
                            f"{link.get('title', '')} {link.get('text', '')}"
                        ).isoformat() if _parse_published_date(
                            f"{link.get('title', '')} {link.get('text', '')}"
                        ) else ""})
        if len(notices) >= MAX_JWC_NOTICE_DETAILS:
            break

    results: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_parse_jwc_competition_article, notice, today, warnings):
                notice["url"]
            for notice in notices
        }
        for future in as_completed(futures):
            url = futures[future]
            try:
                results[url] = future.result()
            except Exception as exc:  # one malformed notice must not abort the sync
                warnings.append(
                    f"读取本科生院竞赛通知失败：{type(exc).__name__}（{url}）"
                )
                results[url] = []
    return [item for notice in notices for item in results.get(notice["url"], [])]


def fetch_competition_notice_archive(today: date | None = None) -> dict[str, Any]:
    """读取竞赛系统公告全量公开索引，并提取可见的历史详情字段。"""
    today = today or shanghai_today()
    warnings: list[str] = []
    index_stats: dict[str, int] = {}
    items = _parse_competition_notices(
        today, warnings, include_archive=True, index_stats=index_stats
    )
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sources = [
        {"name": "云南大学学科竞赛管理系统历史通知详情",
         "url": item["source_url"],
         "discovery_url": COMPETITION_NOTICE_INDEX_URL}
        for item in items if item.get("source_url")
    ]
    return {
        "schema_version": 2,
        "as_of": today.isoformat(),
        "fetched_at": timestamp,
        "index_stats": index_stats,
        "warnings": warnings,
        "sources": sources,
        "items": items,
    }


def _parse_activity_listings(
        today: date, warnings: list[str]
) -> tuple[dict[str, tuple[date, str]], list[dict[str, Any]]]:
    """从文体活动、讲座论坛的全部官方分页抓取活动标题和发布日期。"""
    published: dict[str, tuple[date, str]] = {}
    by_identity: dict[tuple[str, str], dict[str, Any]] = {}
    for index_url in ACTIVITY_LIST_URLS:
        for page_url, links, _page_html in _iter_index_link_pages(
                index_url, warnings, max_pages=MAX_ACTIVITY_INDEX_PAGES):
            for link in links:
                full_url = _absolute(link["url"], page_url)
                parsed = urlparse(full_url)
                is_wechat = parsed.hostname == "mp.weixin.qq.com"
                is_ynu_article = (parsed.hostname == "www.ynu.edu.cn"
                                  and "/info/" in parsed.path)
                if not (is_wechat or is_ynu_article) or not _valid_source_url(full_url):
                    continue
                listing_text = f"{link['title']} {link['text']}"
                published_at = _parse_published_date(listing_text)
                if published_at:
                    published[full_url] = (published_at, page_url)
                title = re.sub(r"\s+", " ", link["title"] or link["text"]).strip()
                title = re.sub(
                    r"\s*20\d{2}[.年/-]\s*\d{1,2}[.月/-]\s*\d{1,2}日?\s*$", "", title
                ).strip()
                if not title:
                    continue
                normalized = _normalise_title(title)
                identity = (full_url, normalized)
                category, tags = _activity_category(title)
                event_format, format_basis = _activity_format(title, listing_text, "")
                item = {
                    "activity_id": f"ynu-index-{normalized[:36]}",
                    "source_id": f"ynu:activity-index:{full_url}:{normalized[:36]}",
                    "kind": "activity",
                    "title": title,
                    "summary": "",
                    "start_date": None,
                    "end_date": None,
                    "time_text": "",
                    "time_slots": [],
                    "location": None,
                    "campus": None,
                    "category": category,
                    "interests": tags,
                    "tags": tags,
                    "format": event_format,
                    "level": None,
                    "registration_status": "unknown",
                    "registration_status_note": "官方活动索引未标注活动日期或报名状态；请以原文为准。",
                    "signup_deadline": None,
                    "source_name": ("云南大学官方微信公众号（官网活动索引）"
                                    if is_wechat else "云南大学官网校园活动详情"),
                    "source_url": full_url,
                    "verification_url": full_url if is_ynu_article else page_url,
                    "discovery_url": page_url,
                    "published_at": published_at.isoformat() if published_at else None,
                    "verified_at": today.isoformat(),
                    "data_basis": {
                        "title": "云南大学官网文体活动/讲座论坛索引",
                        "published_at": link["text"],
                        "format": format_basis,
                        "activity_index_observation": {
                            "url": page_url,
                            "observed_at": today.isoformat(),
                            "published_at_text": link["text"],
                            "scope": "索引可见标题与发布日期；正文级活动详情未在此页核验。",
                        },
                        "event_details": "索引页只提供标题和发布日期；活动日期、地点与报名状态未从正文核验。",
                    },
                }
                previous = by_identity.get(identity)
                if previous:
                    # 同一文章可能同时挂在文体活动和讲座论坛索引里。
                    previous.setdefault("discovery_urls", [previous["discovery_url"]])
                    if page_url not in previous["discovery_urls"]:
                        previous["discovery_urls"].append(page_url)
                else:
                    by_identity[identity] = item
    items = list(by_identity.values())
    detail_candidates = [
        (index, item) for index, item in enumerate(items)
        if urlparse(str(item.get("source_url") or "")).hostname == "www.ynu.edu.cn"
        and re.fullmatch(r"/info/\d+/\d+\.htm",
                         urlparse(str(item.get("source_url") or "")).path)
        and any(not item.get(field) for field in
                ("time_text", "start_date", "location", "summary"))
    ][:MAX_YNU_ACTIVITY_DETAILS]
    if detail_candidates:
        enriched_items: dict[int, dict[str, Any] | None] = {}
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(_parse_ynu_activity_article, item, today, warnings): index
                for index, item in detail_candidates
            }
            for future in as_completed(futures):
                index = futures[future]
                try:
                    enriched_items[index] = future.result()
                except Exception as exc:  # one malformed page must not abort the full sync
                    warnings.append(f"读取校级活动详情失败：{type(exc).__name__}")
                    enriched_items[index] = None
        for index, enriched in enriched_items.items():
            if enriched:
                items[index] = enriched
    return published, items


def _source_listing_dates(today: date, warnings: list[str]) -> dict[str, tuple[date, str]]:
    """兼容旧调用方，返回官方列表页中来源链接的发布日期映射。"""
    return _parse_activity_listings(today, warnings)[0]


def _parse_home_activities(today: date, published: dict[str, tuple[date, str]],
                           warnings: list[str]) -> list[dict[str, Any]]:
    parser = _ActivityCardParser()
    parser.feed(_fetch_html(HOME_URL))
    if not parser.cards:
        raise SourceSyncError("官网首页没有识别到活动卡片，拒绝覆盖现有目录")
    items: list[dict[str, Any]] = []
    for card in parser.cards:
        source_url = _absolute(card["url"], HOME_URL)
        if not _valid_source_url(source_url):
            continue
        start_date, end_date = _parse_event_window(card["time_text"], today)
        category, tags = _activity_category(card["title"], card["time_text"])
        event_format, format_basis = _activity_format(
            card["title"], card["time_text"], card["location"])
        publication = published.get(source_url)
        parsed_source = urlparse(source_url)
        is_direct_ynu_article = (
            parsed_source.hostname == "www.ynu.edu.cn"
            and re.fullmatch(r"/info/\d+/\d+\.htm", parsed_source.path)
        )
        verification_url = source_url if is_direct_ynu_article else HOME_URL
        published_at = publication[0].isoformat() if publication else None
        item: dict[str, Any] = {
            "activity_id": f"ynu-event-{_normalise_title(card['title'])[:36]}",
            "source_id": f"ynu:event:{source_url}",
            "kind": "activity",
            "title": card["title"],
            "summary": "",
            "start_date": start_date,
            "end_date": end_date,
            "time_text": card["time_text"],
            "time_slots": _activity_time_slots(card["time_text"], start_date, end_date),
            "location": card["location"] or None,
            "campus": ("呈贡校区" if "呈贡" in card["location"] else
                       "东陆校区" if "东陆" in card["location"] else None),
            "category": category,
            "interests": tags,
            "tags": tags,
            "format": event_format,
            "level": None,
            "registration_status": "unknown",
            "registration_status_note": "官网索引未标明当前报名状态；请以对应活动原文为准。",
            "signup_deadline": None,
            "source_name": ("云南大学官方微信公众号"
                            if urlparse(source_url).hostname == "mp.weixin.qq.com"
                            else "云南大学官网校园活动栏"),
            "source_url": source_url,
            "verification_url": verification_url,
            "discovery_url": HOME_URL,
            "published_at": published_at,
            "verified_at": today.isoformat(),
            "data_basis": {
                "title": "云南大学官网首页活动卡",
                "time": card["time_text"],
                "location": card["location"],
                "home_activity_card_observation": {
                    "url": HOME_URL,
                    "observed_at": today.isoformat(),
                    "title": card["title"],
                    "time_text": card["time_text"],
                    "location": card["location"],
                },
                **({"activity_index_observation": {
                    "url": publication[1],
                    "observed_at": today.isoformat(),
                    "published_at": published_at,
                    "scope": "用于核对活动标题及发布日期；时间和地点以首页活动卡字段为依据。",
                }} if publication else {}),
                "format": format_basis,
                "classification": "由标题关键词生成的检索标签，不代表主办方分类",
            },
        }
        items.append(item)
    return items


def _ensure_unique_activity_ids(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Disambiguate title-derived IDs when distinct source records share a title."""
    by_id: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        activity_id = str(item.get("activity_id") or "")
        if activity_id:
            by_id.setdefault(activity_id, []).append(item)
    for activity_id, group in by_id.items():
        if len(group) < 2:
            continue
        for index, item in enumerate(group, 1):
            identity = f"{item.get('source_url') or ''}|{item.get('source_id') or ''}"
            suffix = (hashlib.sha256(identity.encode("utf-8")).hexdigest()[:10]
                      if identity.strip("|") else f"{index:02d}")
            item["activity_id"] = f"{activity_id}-{suffix}"
    return items

def _activity_record_date_key(item: dict[str, Any]) -> tuple[str, str] | None:
    start = str(item.get("start_date") or "")
    end = str(item.get("end_date") or "")
    return (start, end) if start or end else None


def _activity_records_conflict(left: dict[str, Any],
                               right: dict[str, Any]) -> bool:
    """Return true when explicit event fields show these rows are distinct."""
    for field in ("start_date", "end_date", "campus"):
        left_value = str(left.get(field) or "").strip().casefold()
        right_value = str(right.get(field) or "").strip().casefold()
        if left_value and right_value and left_value != right_value:
            return True

    left_location = re.sub(r"\s+", "", str(left.get("location") or "")).casefold()
    right_location = re.sub(r"\s+", "", str(right.get("location") or "")).casefold()
    if left_location and right_location and left_location != right_location:
        return True

    left_slots = left.get("time_slots")
    right_slots = right.get("time_slots")
    if left_slots and right_slots:
        if json.dumps(left_slots, ensure_ascii=False, sort_keys=True) != json.dumps(
                right_slots, ensure_ascii=False, sort_keys=True):
            return True
    else:
        left_time = re.sub(r"\s+", "", str(left.get("time_text") or "")).casefold()
        right_time = re.sub(r"\s+", "", str(right.get("time_text") or "")).casefold()
        if left_time and right_time and left_time != right_time:
            return True
    return False


def _activity_record_richness(item: dict[str, Any]) -> tuple[int, int, str]:
    fields = (
        "start_date", "end_date", "time_text", "time_slots", "location", "campus",
        "summary", "speaker", "audience", "registration_method", "signup_deadline",
        "activity_details", "organization_details",
    )
    score = sum(2 if item.get(field) not in (None, "", [], {}) else 0
                for field in fields)
    source_id = str(item.get("source_id") or "")
    if source_id.startswith("ynu:event:"):
        score += 8
    basis = item.get("data_basis") or {}
    if basis.get("official_article_observation") or basis.get("original_body"):
        score += 20
    if basis.get("home_activity_card_observation"):
        score += 8
    return score, len(basis), source_id


def _merge_activity_record_pair(
        left: dict[str, Any], right: dict[str, Any]
) -> dict[str, Any]:
    """Merge duplicate-source evidence while retaining the richer event row."""
    primary, secondary = sorted(
        (left, right), key=_activity_record_richness, reverse=True)
    merged = _merge_verified_enrichment(primary, secondary)

    # Keep the best-known stable identity, while recording the alternate source
    # IDs in provenance so a later sync can still be audited.
    for field in ("activity_id", "source_id", "source_url", "title",
                  "source_name", "verification_url", "discovery_url"):
        if primary.get(field):
            merged[field] = primary[field]
        elif secondary.get(field):
            merged[field] = secondary[field]

    primary_basis = primary.get("data_basis") or {}
    secondary_basis = secondary.get("data_basis") or {}
    basis = {**secondary_basis, **(merged.get("data_basis") or {}), **primary_basis}
    for observation_key in (
            "activity_index_observation", "home_activity_card_observation"):
        observations: dict[str, Any] = {}
        for source_basis in (secondary_basis, primary_basis):
            value = source_basis.get(observation_key)
            if isinstance(value, dict):
                observations.update(value)
        if observations:
            basis[observation_key] = observations

    listing_details = next((value for source_basis in
                            (secondary_basis, primary_basis)
                            if isinstance((value := source_basis.get("event_details")), str)
                            and "索引页只提供标题和发布日期" in value), None)
    home_observation = basis.get("home_activity_card_observation")
    if isinstance(home_observation, dict) and listing_details:
        index_observation = dict(basis.get("activity_index_observation") or {})
        index_observation.setdefault("url", secondary.get("discovery_url") or "")
        index_observation["event_details"] = listing_details
        basis["activity_index_observation"] = index_observation
        card_fields = []
        if (merged.get("start_date") or merged.get("end_date")
                or merged.get("time_text")):
            card_fields.append("日期/时间")
        if merged.get("location"):
            card_fields.append("地点")
        if card_fields:
            basis["event_details"] = (
                f"{'、'.join(card_fields)}依据云南大学官网首页活动卡可见字段记录；"
                "关联原文正文尚未核验，报名状态仍为未知。"
            )
        else:
            basis["event_details"] = (
                "官网首页活动卡未提供可核验的日期、时间或地点；"
                "关联原文正文和报名状态尚未核验。"
            )

    source_ids = list(dict.fromkeys([
        *(primary.get("merged_source_ids") or []),
        primary.get("source_id"),
        *(secondary.get("merged_source_ids") or []),
        secondary.get("source_id"),
    ]))
    source_ids = [value for value in source_ids if value]
    if len(source_ids) > 1:
        basis["merged_source_ids"] = source_ids
    merged["data_basis"] = basis

    discoveries = list(dict.fromkeys([
        *(primary.get("discovery_urls") or [primary.get("discovery_url")]),
        *(secondary.get("discovery_urls") or [secondary.get("discovery_url")]),
    ]))
    merged["discovery_urls"] = [url for url in discoveries if url]
    related_sources: list[Any] = []
    seen_related: set[str] = set()
    for record in (primary, secondary):
        values = record.get("related_sources") or []
        if not isinstance(values, list):
            values = [values]
        for value in values:
            marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if marker not in seen_related:
                seen_related.add(marker)
                related_sources.append(value)
    if related_sources:
        merged["related_sources"] = related_sources
    return merged


def _deduplicate_activity_records(
        items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge only same-source, same-title event rows with compatible evidence."""
    groups: dict[tuple[str, str, str], list[tuple[int, dict[str, Any]]]] = {}
    passthrough: list[tuple[int, dict[str, Any]]] = []
    for index, item in enumerate(items):
        url = str(item.get("source_url") or "")
        title = _normalise_title(str(item.get("title") or ""))
        if item.get("kind") != "activity" or not url or not title:
            passthrough.append((index, item))
            continue
        key = (str(item.get("kind") or ""), url, title)
        groups.setdefault(key, []).append((index, item))

    output = passthrough[:]
    for records in groups.values():
        if len(records) == 1:
            output.extend(records)
            continue

        clusters: list[dict[str, Any]] = []
        undated: list[tuple[int, dict[str, Any]]] = []
        for index, item in records:
            date_key = _activity_record_date_key(item)
            if date_key is None:
                undated.append((index, item))
                continue
            matches = [cluster for cluster in clusters
                       if cluster["date_key"] == date_key
                       and not _activity_records_conflict(cluster["item"], item)]
            if len(matches) == 1:
                cluster = matches[0]
                cluster["item"] = _merge_activity_record_pair(cluster["item"], item)
                cluster["first_index"] = min(cluster["first_index"], index)
            else:
                clusters.append({"date_key": date_key, "item": item,
                                 "first_index": index})

        for index, item in undated:
            matches = [cluster for cluster in clusters
                       if not _activity_records_conflict(cluster["item"], item)]
            if len(matches) == 1:
                cluster = matches[0]
                cluster["item"] = _merge_activity_record_pair(cluster["item"], item)
                cluster["first_index"] = min(cluster["first_index"], index)
            else:
                # Without dates, do not guess which of several same-title
                # sessions this index row describes; keep the observation.
                output.append((index, item))
        output.extend((cluster["first_index"], cluster["item"])
                      for cluster in clusters)
    output.sort(key=lambda row: row[0])
    return [item for _, item in output]


def _merge_activity_records(
        home_items: list[dict[str, Any]], listing_items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge matching homepage/listing records without collapsing distinct sessions."""
    merged: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}
    for item in [*listing_items, *home_items]:
        time_identity = (json.dumps(item.get("time_slots"), ensure_ascii=False,
                                    sort_keys=True)
                         if item.get("time_slots") else
                         re.sub(r"\s+", "", str(item.get("time_text") or "")))
        location_identity = re.sub(r"\s+", "", str(item.get("location") or ""))
        key = (
            str(item.get("source_url") or ""),
            _normalise_title(str(item.get("title") or "")),
            str(item.get("start_date") or ""),
            str(item.get("end_date") or ""),
            time_identity,
            location_identity,
        )
        previous = merged.get(key)
        if not previous:
            merged[key] = item
            continue
        merged[key] = _merge_activity_record_pair(previous, item)
    return _deduplicate_activity_records(list(merged.values()))


def _parse_wechat_highlights(today: date, warnings: list[str]) -> list[dict[str, Any]]:
    cutoff = today - timedelta(days=RECENT_HIGHLIGHT_DAYS)
    items: list[dict[str, Any]] = []
    for page_url, links, _page_html in _iter_index_link_pages(
            WECHAT_INDEX_URL, warnings, max_pages=MAX_RECENT_INDEX_PAGES,
            stop_before=cutoff):
        for link in links:
            url = _absolute(link["url"], page_url)
            if urlparse(url).hostname != "mp.weixin.qq.com":
                continue
            published_at = _parse_published_date(f"{link['title']} {link['text']}")
            if published_at and not cutoff <= published_at <= today:
                continue
            title = re.sub(r"^(?:【微信】|〖微信〗|\[微信\])\s*", "", link["text"]).strip()
            title = re.sub(r"\s*20\d{2}[.年/-]\d{1,2}[.月/-]\d{1,2}日?$", "", title).strip()
            if not title:
                continue
            items.append({
                "activity_id": f"ynu-wechat-{_normalise_title(title)[:36]}",
                "source_id": f"ynu:wechat:{url}",
                "kind": "highlight",
                "title": title,
                # The public index exposes the title/date and article link, not article prose.
                "summary": "",
                "published_at": published_at.isoformat() if published_at else None,
                "source_name": "云南大学官方微信公众号（云大融媒索引）",
                "source_url": url,
                "verification_url": WECHAT_INDEX_URL,
                "discovery_url": page_url,
                "verified_at": today.isoformat(),
                "data_basis": {"title": "云南大学官网云大融媒社交媒体索引"},
            })
    return items


def _parse_news_highlights(today: date, warnings: list[str]) -> list[dict[str, Any]]:
    cutoff = today - timedelta(days=RECENT_HIGHLIGHT_DAYS)
    items: list[dict[str, Any]] = []
    for page_url, _links, page_html in _iter_index_link_pages(
            NEWS_INDEX_URL, warnings, max_pages=MAX_RECENT_INDEX_PAGES,
            stop_before=cutoff):
        parser = _NewsCardParser()
        parser.feed(page_html)
        for card in parser.cards:
            published_at = _parse_published_date(card["date"])
            if not published_at or not cutoff <= published_at <= today:
                continue
            source_url = _absolute(card["url"], page_url)
            if not _valid_source_url(source_url):
                continue
            title = card["title"]
            summary = re.sub(r"\s+", " ", card["summary"]).strip()
            summary = re.sub(r"(?:\.\.\.|…|\.\.\.)\s*$", "", summary).strip()
            if len(summary) > 220:
                summary = summary[:217].rstrip() + "…"
            category, tags = _activity_category(title)
            items.append({
                "activity_id": f"ynu-news-{_normalise_title(title)[:36]}",
                "source_id": f"ynu:news:{source_url}",
                "kind": "highlight",
                "title": title,
                "summary": summary or title,
                "published_at": published_at.isoformat(),
                "category": category,
                "interests": tags,
                "tags": tags,
                "source_name": "云南大学官网·云大要闻",
                "source_url": source_url,
                "verification_url": source_url,
                "discovery_url": page_url,
                "verified_at": today.isoformat(),
                "data_basis": {
                    "title": "云南大学官网云大要闻索引",
                    "summary": "官网列表摘要",
                    "classification": "由标题关键词生成的检索标签",
                },
            })
    return items


def _merge_highlights(wechat: list[dict[str, Any]],
                      news: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    # The target assistant cites official WeChat posts for highlights. Keep those
    # posts as the primary records and use matching YNU news only to enrich them.
    # Website-only news is not presented as a WeChat highlight.
    merged: list[dict[str, Any]] = []
    for post in wechat:
        match = next((item for item in news if _titles_match(post["title"], item["title"])), None)
        item = dict(post)
        if match:
            if not item.get("published_at"):
                item["published_at"] = match.get("published_at")
            if not item.get("published_at"):
                continue
            if not (today - timedelta(days=RECENT_HIGHLIGHT_DAYS)
                    <= date.fromisoformat(item["published_at"]) <= today):
                continue
            item["summary"] = match.get("summary") or ""
            item["source_name"] = "云南大学官方微信公众号（官网文章可核验）"
            item["verification_url"] = match.get("verification_url") or item["verification_url"]
            if item["summary"]:
                item.setdefault("data_basis", {})["summary"] = "云南大学官网云大要闻匹配摘要"
        if item.get("published_at"):
            published_at = date.fromisoformat(item["published_at"])
            if today - timedelta(days=RECENT_HIGHLIGHT_DAYS) <= published_at <= today:
                merged.append(item)
    # Keep one record per title while preserving the direct WeChat article URL.
    result: list[dict[str, Any]] = []
    for item in sorted(merged, key=lambda row: row.get("published_at") or "", reverse=True):
        duplicate = next((prior for prior in result
                          if _titles_match(item["title"], prior["title"])), None)
        if duplicate:
            if item.get("wechat_url") and not duplicate.get("wechat_url"):
                duplicate["wechat_url"] = item["wechat_url"]
            continue
        result.append(item)
    return result


class _JobfairBodyTextParser(HTMLParser):
    """Extract readable text from the public job-fair detail body."""

    def __init__(self, base_url: str = JOBFAIR_DETAIL_URL_TEMPLATE) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.parts: list[str] = []
        self.image_urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "img":
            return
        src = dict(attrs).get("src")
        if not src:
            return
        embedded_url = urljoin(self.base_url, src.strip())
        parsed = urlparse(embedded_url)
        if parsed.hostname not in JOBFAIR_ASSET_HOSTS:
            return
        image_url = (
            JOBFAIR_VERIFIED_HTTPS_UPGRADES.get(embedded_url)
            if parsed.scheme == "http" else
            embedded_url if parsed.scheme == "https" else None
        )
        if not image_url:
            return
        if image_url not in self.image_urls:
            self.image_urls.append(image_url)

    def handle_data(self, data: str) -> None:
        value = data.strip()
        if value:
            self.parts.append(value)


def _jobfair_page_data(page_html: str) -> dict[str, Any]:
    """Decode the JSON assigned to PAGE_DATA in a job-fair detail page."""
    marker = re.search(r"(?:window\.)?PAGE_DATA\s*=\s*", page_html)
    if not marker:
        raise SourceSyncError("云就业双选会详情页缺少 PAGE_DATA")
    start = marker.end()
    depth = 0
    in_string = False
    escaped = False
    for end in range(start, len(page_html)):
        char = page_html[end]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    payload = json.loads(page_html[start:end + 1])
                except json.JSONDecodeError as exc:
                    raise SourceSyncError("云就业双选会详情数据无法解析") from exc
                if isinstance(payload, dict):
                    return payload
                break
    raise SourceSyncError("云就业双选会详情数据不完整")


def _jobfair_datetime(value: Any) -> datetime | None:
    """Parse local date-times and Unix timestamps used by the job platform."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    if isinstance(value, (int, float)) or re.fullmatch(r"\d{10}(?:\d{3})?", text):
        try:
            timestamp = float(text)
            if len(text) == 13:
                timestamp /= 1000
            local_zone = timezone(timedelta(hours=8))
            return datetime.fromtimestamp(timestamp, tz=local_zone).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        match = re.search(
            r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?"
            r"(?:[ T]+(\d{1,2})[:：](\d{2}))?",
            text,
        )
        if not match:
            return None
        year, month, day, hour, minute = match.groups()
        try:
            return datetime(int(year), int(month), int(day),
                            int(hour or 0), int(minute or 0))
        except ValueError:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
    return parsed


def _jobfair_audience(body: str) -> str | None:
    match = re.search(
        r"(?:招聘对象|参会对象)\s*[:：]?\s*(.{1,120}?)"
        r"(?=(?:[一二三四五六七八九十\d]+[、.．])|$)",
        body,
    )
    if not match:
        match = re.search(r"(?:招聘对象|参会对象)\s*[:：]?\s*([^。；;]{2,120})", body)
    if not match:
        return None
    audience = _clean_notice_text(match.group(1)).strip(" ：:，,。；;")
    return audience or None


def _jobfair_activity_id(title: str, event_date: date, fair_id: str) -> str:
    if "文史哲" in title:
        slug = "humanities-first"
    elif "理工" in title:
        slug = "stem-first"
    elif "教育行业" in title:
        slug = "education"
    else:
        slug = f"fair-{fair_id}"
    return f"ynu-jobfair-{event_date.isoformat()}-{slug}"


def _parse_jobfair_detail(row: dict[str, Any], today: date,
                          warnings: list[str]) -> dict[str, Any] | None:
    fair_id = str(row.get("fair_id") or "").strip()
    if not fair_id.isdigit():
        return None
    detail_url = JOBFAIR_DETAIL_URL_TEMPLATE.format(fair_id=fair_id)
    try:
        page_html = _fetch_html(detail_url)
        page_data = _jobfair_page_data(page_html)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return None
    jobfair = page_data.get("jobfair")
    if not isinstance(jobfair, dict) or str(jobfair.get("fair_id") or "") != fair_id:
        warnings.append(f"云就业双选会详情编号不匹配，已跳过：{fair_id}")
        return None

    listed_title = re.sub(r"\s+", " ", str(row.get("title") or "")).strip()
    title = re.sub(r"\s+", " ", str(jobfair.get("title") or "")).strip()
    if (not title or not listed_title
            or _normalise_title(title) != _normalise_title(listed_title)):
        warnings.append(f"云就业双选会标题与详情不匹配，已跳过：{fair_id}")
        return None

    listed_start = _jobfair_datetime(row.get("meet_day"))
    start = _jobfair_datetime(jobfair.get("meet_time"))
    end = (_jobfair_datetime(jobfair.get("meet_end_time"))
           or _jobfair_datetime(row.get("meet_end_time")))
    employer_deadline_field = (
        _jobfair_datetime(jobfair.get("sign_end_time"))
        or _jobfair_datetime(row.get("sign_end_time"))
    )
    if (not listed_start or not start or not end
            or start.date() != listed_start.date() or end <= start):
        warnings.append(f"云就业双选会时间字段不完整或与清单不符，已跳过：{fair_id}")
        return None
    listed_clock = re.search(r"(\d{1,2})[:：](\d{2})", str(row.get("meet_time") or ""))
    if (listed_clock and
            (int(listed_clock.group(1)), int(listed_clock.group(2)))
            != (start.hour, start.minute)):
        warnings.append(f"云就业双选会开始时间与清单不匹配，已跳过：{fair_id}")
        return None

    location = re.sub(r"\s+", " ", str(jobfair.get("address") or row.get("address") or "")).strip()
    if not location:
        warnings.append(f"云就业双选会缺少地点，已跳过：{fair_id}")
        return None
    body_parser = _JobfairBodyTextParser(detail_url)
    body_parser.feed(str(jobfair.get("content") or ""))
    body = _clean_notice_text(" ".join(body_parser.parts))
    audience = _jobfair_audience(body)
    if not audience:
        warnings.append(
            f"云就业双选会详情未能核实招聘对象，活动保留且对象标为未知：{fair_id}"
        )

    body_deadline = None
    deadline_match = re.search(
        r"网络预约截止时间(?:为|是|[:：])?\s*(20\d{2})年\s*"
        r"(\d{1,2})月\s*(\d{1,2})日[^\d]{0,24}(\d{1,2})[:：](\d{2})",
        body,
    )
    if deadline_match:
        try:
            body_deadline = datetime(*(int(value) for value in deadline_match.groups()))
        except ValueError:
            body_deadline = None
    employer_rule_verified = (
        ("用人单位报名流程" in body or "单位报名流程" in body)
        and "网络预约截止时间" in body
    )
    if (employer_rule_verified and body_deadline and employer_deadline_field
            and body_deadline != employer_deadline_field):
        warnings.append(f"云就业双选会单位截止时间与详情正文不一致，已跳过：{fair_id}")
        return None
    employer_deadline = None
    if employer_rule_verified:
        employer_deadline = body_deadline or employer_deadline_field
    employer_deadline_text = (
        employer_deadline.strftime("%Y-%m-%d %H:%M") if employer_deadline else None
    )
    entry_rule_verified = (
        "平安云大" in body
        and ("入校预约" in body or "预约入校" in body)
        and "北门" in body
    )
    registration_parts: list[str] = []
    if employer_rule_verified:
        unit_rule = "用人单位通过云南大学云就业平台预约招聘会"
        if employer_deadline_text:
            unit_rule += f"，单位报名截止为{employer_deadline_text}"
        registration_parts.append(unit_rule + "。该截止仅适用于用人单位。")
    else:
        registration_parts.append("官方详情未明确用人单位报名截止。")
    if entry_rule_verified:
        registration_parts.append(
            "参会毕业生需通过“平安云大”微信公众号线上预约入校；审核通过后从校区北门入校。"
        )
    else:
        registration_parts.append("学生是否需另行报名或如何预约入校，官方详情未明确。")
    registration_method = "".join(registration_parts)

    event_date = start.date()
    end_date = end.date()
    if end_date == event_date:
        time_text = f"{start:%Y-%m-%d %H:%M}—{end:%H:%M}"
    else:
        time_text = f"{start:%Y-%m-%d %H:%M}—{end:%Y-%m-%d %H:%M}"
    now = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    activity_status = (
        "planned" if now < start else
        "ongoing" if now <= end else
        "ended"
    )
    online = str(jobfair.get("is_online") or row.get("is_online") or "").lower()
    event_format = "线上" if online in {"1", "true", "yes"} else "线下"
    campus = ("呈贡校区" if "呈贡校区" in location else
              "东陆校区" if "东陆校区" in location else None)
    employer_note = (
        f"官方详情列出的{employer_deadline_text}为用人单位预约截止时间；"
        "学生报名状态未说明，因此保持未知。"
        if employer_deadline_text else
        "官方详情未确认学生报名状态，因此保持未知；请以专场详情为准。"
    )
    student_entry_detail = (
        "参会毕业生需通过“平安云大”微信公众号线上预约入校；审核通过后从校区北门入校。"
        if entry_rule_verified else
        "官方详情未说明学生是否需另行报名或如何预约入校；学生报名状态保持未知。"
    )
    activity_details = [
        {"label": "活动时间", "value": time_text},
        {"label": "活动地点", "value": location},
        {"label": "参会对象", "value": audience or "官方详情未明确参会对象"},
    ]
    if employer_deadline_text:
        activity_details.append({
            "label": "用人单位预约截止",
            "value": employer_deadline_text,
        })
    activity_details.append({
        "label": "学生报名与入校",
        "value": student_entry_detail,
    })
    return {
        "activity_id": _jobfair_activity_id(title, event_date, fair_id),
        "source_id": f"ynu:jobfair:{fair_id}",
        "kind": "activity",
        "title": title,
        "summary": (f"面向{audience}的校园招聘会。" if audience else
                    "校园招聘会；官方详情未明确参会对象。"),
        "start_date": event_date.isoformat(),
        "end_date": end_date.isoformat(),
        "time_text": time_text,
        "time_slots": _activity_time_slots(time_text, event_date.isoformat(),
                                           end_date.isoformat()),
        "location": location,
        "campus": campus,
        "category": "就业招聘",
        "interests": ["就业招聘", "校园招聘", "双选会"],
        "tags": ["就业招聘", "校园招聘", "双选会"],
        "format": event_format,
        "level": "校级",
        "audience": audience,
        "registration_method": registration_method,
        "activity_status": activity_status,
        "activity_details": activity_details,
        "registration_status": "unknown",
        "registration_status_note": employer_note,
        "signup_deadline": None,
        "employer_signup_deadline": employer_deadline_text,
        "source_name": "云南大学云就业平台双选会详情",
        "source_url": detail_url,
        "verification_url": detail_url,
        "discovery_url": JOBFAIR_LIST_URL,
        "discovery_urls": [JOBFAIR_LIST_URL],
        "published_at": None,
        "verified_at": today.isoformat(),
        "data_basis": {
            "title": "云南大学云就业平台公开双选会清单与专场详情",
            "event_date": "详情页 PAGE_DATA.jobfair.meet_time / meet_end_time；并与清单日期核对",
            "time": "详情页专场时间字段；与公开清单开始时刻核对",
            "location": "详情页专场地点字段",
            "audience": ("详情正文“招聘对象”字段" if audience else
                         "详情正文未提供可提取的招聘对象字段；保留为未知"),
            "registration": "将用人单位报名截止与学生报名状态分开；学生状态未说明时保留未知",
            "official_listing_observation": {
                "endpoint_url": JOBFAIR_LIST_URL,
                "fair_id": fair_id,
                "title": listed_title,
                "meet_day": str(row.get("meet_day") or ""),
                "meet_time": str(row.get("meet_time") or ""),
            },
            "official_detail_observation": {
                "detail_url": detail_url,
                "fair_id": fair_id,
                "title": title,
                "meet_time": str(jobfair.get("meet_time") or ""),
                "meet_end_time": str(jobfair.get("meet_end_time") or ""),
                "location": location,
                "audience": audience,
                "poster_urls": body_parser.image_urls,
                "employer_signup_deadline": employer_deadline_text,
                "campus_entry_rule_verified": entry_rule_verified,
            },
            "scope_limit": (
                "官方详情未说明参会对象、学生是否需要另行报名或学生活动报名开放状态；"
                "用人单位截止不代表学生报名截止。"
                if not audience else
                "官方详情未说明学生是否需要另行报名或学生活动报名开放状态；"
                "用人单位截止不代表学生报名截止。"
            ),
            "retrieval_method": "读取云就业平台公开双选会接口，并按 fair_id 核对专场详情页 PAGE_DATA 与正文。",
        },
    }


def _parse_jobfair_activities(today: date, warnings: list[str]
                              ) -> list[dict[str, Any]]:
    """Discover upcoming fairs from the official public job-fair panel."""
    try:
        listing = _fetch_json(JOBFAIR_LIST_URL)
    except SourceSyncError as exc:
        warnings.append(str(exc))
        return []
    if str(listing.get("code")) not in {"1", "200"}:
        warnings.append("云就业双选会清单接口未返回成功状态")
        return []
    rows = listing.get("data")
    if not isinstance(rows, list):
        warnings.append("云就业双选会清单接口的数据格式无法识别")
        return []

    upcoming: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        event_date = _jobfair_datetime(row.get("meet_day"))
        if not event_date or event_date.date() < today:
            continue
        fair_id = str(row.get("fair_id") or "").strip()
        if not fair_id.isdigit() or fair_id in seen_ids:
            continue
        seen_ids.add(fair_id)
        upcoming.append(row)
    upcoming.sort(key=lambda row: (
        _jobfair_datetime(row.get("meet_day")) or datetime.max,
        str(row.get("fair_id") or ""),
    ))
    if len(upcoming) > MAX_UPCOMING_JOBFAIRS:
        warnings.append(
            f"云就业未来专场超过{MAX_UPCOMING_JOBFAIRS}场；仅读取最近的专场详情。"
        )
        upcoming = upcoming[:MAX_UPCOMING_JOBFAIRS]
    if not upcoming:
        return []

    results: dict[str, dict[str, Any] | None] = {}
    with ThreadPoolExecutor(max_workers=min(4, len(upcoming))) as executor:
        futures = {
            executor.submit(_parse_jobfair_detail, row, today, warnings):
                str(row.get("fair_id"))
            for row in upcoming
        }
        for future in as_completed(futures):
            fair_id = futures[future]
            try:
                results[fair_id] = future.result()
            except Exception as exc:  # Keep one malformed page from aborting the refresh.
                warnings.append(f"读取云就业双选会详情失败：{type(exc).__name__}（{fair_id}）")
                results[fair_id] = None
    return [results[str(row.get("fair_id"))] for row in upcoming
            if results.get(str(row.get("fair_id")))]


def fetch_official_catalog(today: date | None = None) -> dict[str, Any]:
    """从学校、就业、学院和竞赛官方索引发现活动及校园亮点。"""
    today = today or shanghai_today()
    warnings: list[str] = []
    publication_dates, listed_activities = _parse_activity_listings(today, warnings)
    home_activities = _parse_home_activities(today, publication_dates, warnings)
    activities = _merge_activity_records(home_activities, listed_activities)
    srees_activities = _parse_srees_activities(today, warnings)
    competition_notices = _parse_competition_notices(today, warnings)
    jwc_notices = _parse_jwc_practice_notices(today, warnings)
    jobfairs = _parse_jobfair_activities(today, warnings)
    wechat = _parse_wechat_highlights(today, warnings)
    news = _parse_news_highlights(today, warnings)
    highlights = _merge_highlights(wechat, news, today)
    catalog_items = _ensure_unique_activity_ids(
        activities + srees_activities + competition_notices + jwc_notices
        + jobfairs + highlights
    )
    if not catalog_items:
        raise SourceSyncError("官方来源没有返回可核验活动或亮点")
    srees_detail_sources = [
        {
            "name": "云南大学地球科学学院官网活动公告详情",
            "url": item["source_url"],
            "title": item["title"],
            "discovery_url": item.get("discovery_url") or SREES_ACTIVITY_INDEX_URL,
        }
        for item in srees_activities
        if item.get("source_url") and item.get("title")
    ]
    jobfair_detail_sources = [
        {
            "name": "云南大学云就业平台双选会专场详情",
            "url": item["source_url"],
            "title": item["title"],
            "discovery_url": JOBFAIR_LIST_URL,
            "fair_id": item.get("source_id", "").rsplit(":", 1)[-1],
        }
        for item in jobfairs
        if item.get("source_url") and item.get("title")
    ]
    jwc_articles = {
        item["source_url"]: item for item in jwc_notices
        if item.get("source_url") and item.get("title")
    }
    jwc_detail_sources = [
        {
            "name": "云南大学本科生院（实践教学科）竞赛通知详情",
            "url": url,
            "title": item["title"],
            "discovery_url": JWC_PRACTICE_INDEX_URL,
        }
        for url, item in jwc_articles.items()
    ]
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "schema_version": 2,
        "synced_at": timestamp,
        "as_of": today.isoformat(),
        "sources": [
            {"name": "云南大学官网首页活动卡", "url": HOME_URL},
            {"name": "云南大学官网文体活动/讲座论坛索引",
             "urls": list(ACTIVITY_LIST_URLS)},
            {"name": "云南大学官方微信公众号索引", "url": WECHAT_INDEX_URL},
            {"name": "云南大学官网云大要闻", "url": NEWS_INDEX_URL},
            {"name": "云南大学地球科学学院官网活动公告",
             "url": SREES_ACTIVITY_INDEX_URL,
             "homepage_url": SREES_HOME_URL,
             "organization_directory": "https://www.ynu.edu.cn/jgsz/jxkyjg.htm"},
            {"name": "云南大学学科竞赛管理系统通知公告",
             "url": COMPETITION_NOTICE_INDEX_URL,
             "lookback_days": COMPETITION_NOTICE_LOOKBACK_DAYS,
             "index_pages_limit": MAX_COMPETITION_NOTICE_INDEX_PAGES,
             "details_limit": MAX_COMPETITION_NOTICE_DETAILS},
            {"name": "云南大学本科生院实践教学科近期公告",
             "url": JWC_PRACTICE_INDEX_URL,
             "recent_index_pages_limit": 1,
             "details_limit": MAX_JWC_NOTICE_DETAILS},
            {"name": "云南大学云就业平台近期双选会公开接口",
             "url": JOBFAIR_LIST_URL,
             "panel_type": 21,
             "panel_id": 6879,
             "upcoming_details_limit": MAX_UPCOMING_JOBFAIRS},
            *srees_detail_sources,
            *jwc_detail_sources,
            *jobfair_detail_sources,
        ],
        "warnings": warnings,
        "items": catalog_items,
    }


def _read_existing(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": 2, "items": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 2, "items": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return {"schema_version": 2, "items": []}
    return payload


def _save_catalog(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temp_path.replace(path)


def _catalog_file_signature(path: Path) -> _CatalogSignature:
    """Cheaply detect an external sync replacing or editing the JSON catalog."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
            getattr(stat, "st_ino", 0))


def _merge_verified_enrichment(previous: dict[str, Any],
                               fresh: dict[str, Any]) -> dict[str, Any]:
    """Keep article-body facts when an index refresh only returns a title/link."""
    previous_basis = previous.get("data_basis") or {}
    fresh_basis = fresh.get("data_basis") or {}
    verified_body = bool(
        previous_basis.get("official_article_observation")
        or previous_basis.get("original_body")
        or previous_basis.get("body_fields_verified")
    )
    merged = {**previous, **fresh}
    if not verified_body:
        # Listing-only refreshes often omit fields observed earlier. Treat an
        # empty fresh value as missing evidence rather than a request to erase
        # the last nonempty catalog value.
        for field, previous_value in previous.items():
            if (previous_value not in (None, "", [], {})
                    and fresh.get(field) in (None, "", [], {})):
                merged[field] = previous_value
        merged["data_basis"] = {**previous_basis, **fresh_basis}
        return merged

    curated_fields = (
        "activity_id", "title", "summary", "published_at", "published_time",
        "published_at_display", "source_published_at", "source_name",
        "start_date", "end_date", "time_text", "time_slots", "location",
        "campus", "category", "interests", "tags", "format", "level",
        "speaker", "audience", "registration_method", "signup_deadline",
        "registration_status", "registration_status_note", "activity_status",
        "activity_details", "organization_details", "related_sources",
        "recommend_without_end_date", "verification_url", "verified_at",
        "department", "college", "activity_module", "credit_reward",
        "credit_value", "credit_note", "capacity",
    )
    for field in curated_fields:
        value = previous.get(field)
        if value not in (None, "", [], {}):
            merged[field] = value
    # Contest notices are parsed from the official live body on every sync.
    # Refresh their itemized details so parser improvements or notice updates are
    # not hidden by the generic preservation rule for manually verified records.
    if (previous.get("source_name") == "云南大学学科竞赛管理系统（官方通知）"
            and fresh.get("source_name") == "云南大学学科竞赛管理系统（官方通知）"
            and fresh.get("activity_details")):
        merged["activity_details"] = fresh["activity_details"]
    jwc_live_source = (
        previous.get("source_name") == "云南大学本科生院（实践教学科）官方通知"
        and fresh.get("source_name") == "云南大学本科生院（实践教学科）官方通知"
    )
    if jwc_live_source:
        # Every JWC stage is rebuilt from its current public notice, so parser
        # changes to eligibility, registration, or schedule fields must replace
        # the previous derived values on the next normal sync. An empty parser
        # result is missing evidence, though, and must not erase a previously
        # verified value such as an online participation mode.
        for field in curated_fields:
            if (field in fresh
                    and fresh[field] not in (None, "", [], {})):
                merged[field] = fresh[field]
        merged["data_basis"] = {**previous_basis, **fresh_basis}
    else:
        merged["data_basis"] = {**fresh_basis, **previous_basis}
    if fresh.get("verified_at"):
        merged["index_checked_at"] = fresh["verified_at"]
    discoveries = list(dict.fromkeys([
        *(previous.get("discovery_urls") or [previous.get("discovery_url")]),
        *(fresh.get("discovery_urls") or [fresh.get("discovery_url")]),
    ]))
    merged["discovery_urls"] = [url for url in discoveries if url]
    return merged


def _merge_source_descriptors(
        previous: list[dict[str, Any]], fresh: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Refresh official sources while retaining distinct links with the same name."""
    merged: dict[tuple[str, str | tuple[str, ...]], dict[str, Any]] = {}
    for source in [*previous, *fresh]:
        name = str(source.get("name") or "")
        if not name:
            continue
        location = source.get("url")
        if location is None:
            location = source.get("urls")
        if isinstance(location, list):
            location_key: str | tuple[str, ...] = tuple(
                sorted(str(url) for url in location)
            )
        else:
            location_key = str(location or "")
        key = (name, location_key)
        old = merged.get(key, {})
        combined = {**old, **source}
        for field, old_value in old.items():
            new_value = source.get(field)
            if isinstance(old_value, list) and isinstance(new_value, list):
                combined[field] = list(dict.fromkeys([*old_value, *new_value]))
        merged[key] = combined
    return list(merged.values())


_URL_REFERENCE_FIELD_RE = re.compile(r"(?:^|_)(?:urls?|links?)$", re.IGNORECASE)


def _catalog_item_url_references(
        item: dict[str, Any]
) -> list[tuple[str, str, dict[str, Any]]]:
    """Collect explicit URL-valued fields and their evidence context."""
    references: list[tuple[str, str, dict[str, Any]]] = []

    def visit(value: Any, path: str, owner: dict[str, Any]) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                key = str(key)
                child_path = f"{path}.{key}" if path else key
                if _URL_REFERENCE_FIELD_RE.search(key):
                    candidates = child if isinstance(child, (list, tuple)) else [child]
                    for candidate in candidates:
                        if not isinstance(candidate, str) or not candidate.strip():
                            continue
                        url = candidate.strip()
                        try:
                            parsed = urlparse(url)
                        except ValueError:
                            continue
                        if parsed.scheme in {"http", "https"} and parsed.hostname:
                            references.append((url, child_path, value))
                visit(child, child_path, value)
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]", owner)

    visit(item, "", item)
    return references


def _missing_catalog_reference_urls(catalog: dict[str, Any]) -> list[str]:
    """Return every explicit item URL absent from the catalog source index."""
    indexed_urls: set[str] = set()
    for source in catalog.get("sources") or []:
        url = source.get("url")
        if isinstance(url, str) and url:
            indexed_urls.add(url)
        urls = source.get("urls")
        if isinstance(urls, (list, tuple)):
            indexed_urls.update(
                value for value in urls if isinstance(value, str) and value
            )
    item_urls = {
        url
        for item in catalog.get("items") or []
        for url, _field_path, _owner in _catalog_item_url_references(item)
    }
    return sorted(item_urls - indexed_urls)


def _missing_catalog_discovery_urls(catalog: dict[str, Any]) -> list[str]:
    """Return discovery entries that should be added to the source index."""
    indexed_urls: set[str] = set()
    for source in catalog.get("sources") or []:
        url = source.get("url")
        if isinstance(url, str) and url:
            indexed_urls.add(url)
        urls = source.get("urls")
        if isinstance(urls, (list, tuple)):
            indexed_urls.update(
                value for value in urls if isinstance(value, str) and value
            )
    discovery_urls: set[str] = set()
    for item in catalog.get("items") or []:
        url = item.get("discovery_url")
        if isinstance(url, str) and url:
            discovery_urls.add(url)
        urls = item.get("discovery_urls")
        if isinstance(urls, (list, tuple)):
            discovery_urls.update(
                url for url in urls if isinstance(url, str) and url
            )
    return sorted(discovery_urls - indexed_urls)


def _missing_catalog_reference_source_descriptors(
        catalog: dict[str, Any]
) -> list[dict[str, Any]]:
    """Describe valid explicit item references missing from the source index."""
    missing = set(_missing_catalog_reference_urls(catalog))
    descriptors: dict[tuple[str, str], dict[str, Any]] = {}
    for item in catalog.get("items") or []:
        for url, field_path, owner in _catalog_item_url_references(item):
            if url not in missing or not _valid_source_url(url):
                continue
            owner_name = (owner.get("account") or owner.get("source_name")
                          or owner.get("label") or item.get("source_name"))
            name = str(owner_name or "\u4e91\u5357\u5927\u5b66\u5b98\u65b9\u6d3b\u52a8\u6765\u6e90")
            if "poster" in field_path.lower() or "image" in field_path.lower():
                suffix = ("\uff08\u4e91\u5c31\u4e1a\u62db\u8058\u6d77\u62a5\uff09"
                          if urlparse(url).hostname in JOBFAIR_ASSET_HOSTS else
                          "\uff08\u516c\u4f17\u53f7\u914d\u56fe\uff09")
                name = f"{name}{suffix}"
            key = (name, url)
            descriptor = descriptors.setdefault(key, {
                "name": name,
                "url": url,
                "reference_field": field_path,
            })
            title = (owner.get("article_title") or owner.get("title")
                     or item.get("title"))
            if isinstance(title, str) and title and not descriptor.get("title"):
                descriptor["title"] = title
            discovery = owner.get("discovery_url") or item.get("discovery_url")
            if (isinstance(discovery, str) and discovery
                    and _valid_source_url(discovery)
                    and not descriptor.get("discovery_url")):
                descriptor["discovery_url"] = discovery
    return list(descriptors.values())


def sync_catalog(path: Path, *, today: date | None = None) -> dict[str, Any]:
    """强制读取并保存官方目录；同步失败时不覆盖上次成功目录。"""
    fresh = fetch_official_catalog(today=today)
    existing = _read_existing(path)
    fresh["sources"] = _merge_source_descriptors(
        existing.get("sources") or [], fresh.get("sources") or []
    )
    by_source: dict[str, dict[str, Any]] = {}
    manual: list[dict[str, Any]] = []
    for item in existing["items"]:
        source_id = str(item.get("source_id") or "")
        if source_id.startswith("ynu:"):
            by_source[source_id] = item
        else:
            manual.append(item)
    for item in fresh["items"]:
        source_id = str(item.get("source_id") or "")
        if source_id:
            previous = by_source.get(source_id)
            by_source[source_id] = (
                _merge_verified_enrichment(previous, item)
                if previous else item
            )
    fresh["items"] = _ensure_unique_activity_ids(
        _deduplicate_activity_records(manual + list(by_source.values()))
    )
    missing_discovery_urls = _missing_catalog_discovery_urls(fresh)
    if missing_discovery_urls:
        fresh["sources"] = _merge_source_descriptors(
            fresh.get("sources") or [],
            [
                {"name": "活动目录条目发现入口", "url": url}
                for url in missing_discovery_urls
            ],
        )
    missing_reference_sources = _missing_catalog_reference_source_descriptors(fresh)
    if missing_reference_sources:
        fresh["sources"] = _merge_source_descriptors(
            fresh.get("sources") or [], missing_reference_sources
        )
    missing_sources = _missing_catalog_reference_urls(fresh)
    if missing_sources:
        preview = ", ".join(missing_sources[:3])
        raise SourceSyncError(
            f"记录原文、核验页或发现入口链接未全部列入来源索引："
            f"{len(missing_sources)}项缺失；"
            f"示例：{preview}。本次目录未写入。"
        )
    _save_catalog(path, fresh)
    return fresh


def load_catalog_with_refresh(path: Path, *, refresh_hours: float = 6.0
                              ) -> tuple[dict[str, Any], str, str | None]:
    """加载本地目录；过期或未同步时尝试刷新，失败则用缓存继续服务。"""
    path = path.resolve()
    key = str(path)
    now = time.time()
    file_signature = _catalog_file_signature(path)
    cached_memory = _MEMORY_CATALOG.get(key)
    if cached_memory and cached_memory[0] > now:
        cached_signature = cached_memory[1]
        if file_signature is None or file_signature == cached_signature:
            cached_error = cached_memory[3]
            return (cached_memory[2], "failed" if cached_error else "cached",
                    cached_error)
        # A sync script or another process replaced the JSON file. Do not keep
        # serving the old process snapshot until the normal memory TTL expires.
        _MEMORY_CATALOG.pop(key, None)

    existing = _read_existing(path)
    existing_signature = _catalog_file_signature(path)
    synced_at = existing.get("synced_at")
    if synced_at:
        try:
            synced = datetime.fromisoformat(str(synced_at).replace("Z", "+00:00"))
            if synced.tzinfo is None:
                synced = synced.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - synced.astimezone(timezone.utc)).total_seconds()
            refresh_window_seconds = max(0.0, refresh_hours) * 3600
            if age < refresh_window_seconds:
                remaining_ttl = min(CATALOG_TTL_SECONDS, refresh_window_seconds - age)
                _MEMORY_CATALOG[key] = (
                    now + remaining_ttl, existing_signature, existing, None)
                return existing, "cached", None
        except ValueError:
            pass

    last_attempt = _LAST_ATTEMPT.get(key, 0.0)
    if now - last_attempt < FAILURE_COOLDOWN_SECONDS:
        return existing, "cooldown", None
    with _SYNC_LOCK:
        last_attempt = _LAST_ATTEMPT.get(key, 0.0)
        if now - last_attempt < FAILURE_COOLDOWN_SECONDS:
            return existing, "cooldown", None
        _LAST_ATTEMPT[key] = now
        try:
            refreshed = sync_catalog(path)
        except (SourceSyncError, OSError) as exc:
            error = str(exc)
            _MEMORY_CATALOG[key] = (
                now + FAILURE_COOLDOWN_SECONDS, existing_signature, existing, error)
            return existing, "failed", error
        _MEMORY_CATALOG[key] = (
            now + CATALOG_TTL_SECONDS, _catalog_file_signature(path), refreshed, None)
        return refreshed, "refreshed", None
