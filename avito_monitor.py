from __future__ import annotations

import argparse
import csv
import datetime as dt
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
import yaml
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Safari/605.1.15",
]


SELECTORS: Dict[str, List[str]] = {
    "item": [
        'div[data-marker="item"]',
        "div.iva-item-root-Se7z4",
    ],
    "title": [
        'h3[itemprop="name"]',
        'a[data-marker="item-title"]',
        "h3",
    ],
    "link": [
        'a[data-marker="item-title"]',
        'a[itemprop="url"]',
        "a[href]",
    ],
    "price_text": [
        'meta[itemprop="price"]',
        'span[data-marker="item-price"]',
        "p[data-marker='item-price']",
    ],
    "location": [
        'div[data-marker="item-location"]',
        "p[data-marker='item-location']",
    ],
    "seller": [
        'div[data-marker="seller-info/name"]',
        'span[data-marker="seller-info/name"]',
    ],
}


@dataclass
class QueryConfig:
    query_label: str
    city_label: str
    url: str
    pages: int


def load_config(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if "queries" not in data or not isinstance(data["queries"], list):
        raise ValueError("config.yaml должен содержать список queries")
    return data


def build_queries(config: Dict[str, Any]) -> List[QueryConfig]:
    default_pages = int(config.get("default_pages", 10))
    queries: List[QueryConfig] = []
    for item in config["queries"]:
        queries.append(
            QueryConfig(
                query_label=str(item.get("query_label", "")).strip(),
                city_label=str(item.get("city_label", "")).strip(),
                url=str(item.get("url", "")).strip(),
                pages=int(item.get("pages", default_pages)),
            )
        )

    invalid = [q for q in queries if not q.query_label or not q.city_label or not q.url]
    if invalid:
        raise ValueError("Каждый query должен содержать query_label, city_label и url")
    return queries


def create_session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=5,
        connect=5,
        read=5,
        backoff_factor=1.2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retries)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def add_or_replace_page(url: str, page_num: int) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if page_num > 1:
        query["p"] = str(page_num)
    else:
        query.pop("p", None)
    new_query = urlencode(query)
    return urlunparse(parsed._replace(query=new_query))


def first_match(node: Tag, selector_keys: Iterable[str]) -> Optional[Tag]:
    for selector in selector_keys:
        found = node.select_one(selector)
        if found is not None:
            return found
    return None


def text_from(node: Optional[Tag]) -> str:
    if node is None:
        return ""
    return node.get_text(" ", strip=True)


def parse_price_value(price_text: str) -> str:
    digits = re.sub(r"\D", "", price_text)
    return digits if digits else ""


def canonicalize_url(base_url: str, raw_url: str) -> str:
    if not raw_url:
        return ""
    absolute = urljoin(base_url, raw_url)
    parsed = urlparse(absolute)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def parse_items(
    html: str,
    base_url: str,
    query_label: str,
    city_label: str,
    page: int,
    collected_at: str,
) -> List[Dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    cards: List[Tag] = []
    for item_selector in SELECTORS["item"]:
        cards = soup.select(item_selector)
        if cards:
            break

    rows: List[Dict[str, str]] = []
    for idx, card in enumerate(cards, start=1):
        title_node = first_match(card, SELECTORS["title"])
        link_node = first_match(card, SELECTORS["link"])
        price_node = first_match(card, SELECTORS["price_text"])
        location_node = first_match(card, SELECTORS["location"])
        seller_node = first_match(card, SELECTORS["seller"])

        price_text = ""
        if price_node is not None:
            if price_node.name == "meta":
                price_text = price_node.get("content", "")
            else:
                price_text = text_from(price_node)

        raw_link = link_node.get("href", "") if link_node else ""

        rows.append(
            {
                "collected_at": collected_at,
                "query_label": query_label,
                "city_label": city_label,
                "page": str(page),
                "position": str(idx),
                "title": text_from(title_node),
                "price_value": parse_price_value(price_text),
                "price_text": price_text,
                "location_text": text_from(location_node),
                "url": canonicalize_url(base_url, raw_link),
                "seller_name": text_from(seller_node),
            }
        )
    return rows


def save_csv(rows: List[Dict[str, str]], label: str, ts: dt.datetime) -> Path:
    day_dir = Path("data") / ts.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    filename = f"avito_{label}_{ts.strftime('%Y%m%dT%H%M%SZ')}.csv"
    out = day_dir / filename

    headers = [
        "collected_at",
        "query_label",
        "city_label",
        "page",
        "position",
        "title",
        "price_value",
        "price_text",
        "location_text",
        "url",
        "seller_name",
    ]

    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
    return out


def build_headers() -> Dict[str, str]:
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
    }


def run(config_path: Path) -> Path:
    config = load_config(config_path)
    queries = build_queries(config)
    min_delay = float(config.get("min_delay_seconds", 2))
    max_delay = float(config.get("max_delay_seconds", 6))

    session = create_session()
    all_rows: List[Dict[str, str]] = []
    seen_urls: Set[str] = set()
    collected_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    for query in queries:
        for page in range(1, query.pages + 1):
            request_url = add_or_replace_page(query.url, page)
            response = session.get(
                request_url,
                headers=build_headers(),
                timeout=(8, 20),
            )
            response.raise_for_status()
            page_rows = parse_items(
                html=response.text,
                base_url=request_url,
                query_label=query.query_label,
                city_label=query.city_label,
                page=page,
                collected_at=collected_at,
            )

            for row in page_rows:
                row_url = row["url"]
                if row_url and row_url in seen_urls:
                    continue
                if row_url:
                    seen_urls.add(row_url)
                all_rows.append(row)

            sleep_time = random.uniform(min_delay, max_delay)
            time.sleep(sleep_time)

    label = "_".join(sorted({q.query_label for q in queries})) or "queries"
    output = save_csv(all_rows, label=label, ts=dt.datetime.now(dt.timezone.utc))
    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Мониторинг выдачи Avito по услугам и сохранение в CSV"
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Путь к config.yaml (по умолчанию ./config.yaml)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = run(Path(args.config))
    print(f"Saved: {output}")


if __name__ == "__main__":
    main()
