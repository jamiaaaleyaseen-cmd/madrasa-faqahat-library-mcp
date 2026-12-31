
import os
import re
import json
import requests
from bs4 import BeautifulSoup
from urllib.parse import quote, urljoin
from fastmcp import FastMCP

BASE = "https://lib.eshia.ir"
PORT = int(os.getenv("PORT", "10000"))

mcp = FastMCP("Madrasa Faqahat Library")

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; FaqahatLibraryMCP/1.0)"
})

CATEGORIES = [
    "فقه", "اصول فقه", "قرآنی", "علوم حدیث", "اخلاق",
    "عقاید", "علوم عقلی", "ادیان و فرق", "سیره",
    "تاریخ و جغرافیا", "ادبیات", "معاجم", "سیاسی",
    "علوم جدید", "مجله‌ها"
]


def get_soup(url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    response.encoding = response.apparent_encoding
    return BeautifulSoup(response.text, "html.parser")


def clean_text(element):
    for tag in element.select(
        "script, style, nav, header, footer, form, button"
    ):
        tag.decompose()

    return re.sub(r"\n{3,}", "\n\n", element.get_text("\n", strip=True))


def extract_book_id(url):
    match = re.search(r"/(\d+)(?:/|$)", url)
    return match.group(1) if match else None


@mcp.tool()
def search_books(query: str, category: str = "", limit: int = 20):
    """
    کتابخانه مدرسه فقاهت میں کتاب کے نام یا مصنف سے تلاش کریں۔
    category اختیاری ہے، مثلاً فقه، اصول فقه یا علوم حدیث۔
    """
    query = query.strip().lower()
    if not query:
        return {"error": "تلاش کے لیے کتاب یا مصنف کا نام لکھیں۔"}

    categories = [category] if category else CATEGORIES
    results = []
    seen = set()

    for cat in categories:
        url = f"{BASE}/{quote(cat)}/all"

        try:
            soup = get_soup(url)
        except requests.RequestException:
            continue

        for link in soup.find_all("a", href=True):
            title = link.get_text(" ", strip=True)
            href = urljoin(BASE, link["href"])
            book_id = extract_book_id(href)

            if not book_id or not title:
                continue

            if query not in title.lower():
                continue

            if book_id in seen:
                continue

            seen.add(book_id)
            results.append({
                "title": title,
                "book_id": book_id,
                "url": href
            })

            if len(results) >= max(1, min(limit, 50)):
                return results

    return results


@mcp.tool()
def get_book_page(book_id: str, volume: int = 1, page: int = 1):
    """
    کتاب کا اصل متن مخصوص جلد اور صفحے سے حاصل کریں۔
    book_id تلاش کے نتائج سے حاصل کریں۔
    """
    if not book_id.isdigit():
        return {"error": "book_id عددی ہونا چاہیے۔"}

    if volume < 1 or page < 1:
        return {"error": "جلد اور صفحہ کم از کم 1 ہونا چاہیے۔"}

    url = f"{BASE}/{book_id}/{volume}/{page}"

    try:
        soup = get_soup(url)
    except requests.RequestException as exc:
        return {"error": str(exc), "url": url}

    title = soup.title.get_text(" ", strip=True) if soup.title else ""

    # صفحے کے مرکزی متن کو حاصل کرنے کی کوشش
    candidates = []
    for selector in ["main", "article", "#content", ".content", "body"]:
        element = soup.select_one(selector)
        if element:
            text = clean_text(element)
            if len(text) > 100:
                candidates.append(text)

    content = max(candidates, key=len) if candidates else ""

    return {
        "book_id": book_id,
        "volume": volume,
        "page": page,
        "title": title,
        "text": content[:18000],
        "source_url": url
    }


@mcp.tool()
def search_within_book(
    book_id: str,
    query: str,
    volume: int = 1,
    max_pages: int = 20
):
    """
    کسی کتاب کے صفحات میں مطلوبہ عبارت تلاش کریں۔
    max_pages سے تلاش کے صفحات کی حد مقرر ہوتی ہے۔
    """
    if not book_id.isdigit():
        return {"error": "book_id عددی ہونا چاہیے۔"}

    query = query.strip().lower()
    if not query:
        return {"error": "تلاش کی عبارت درج کریں۔"}

    max_pages = max(1, min(max_pages, 50))
    matches = []

    for page in range(1, max_pages + 1):
        url = f"{BASE}/{book_id}/{volume}/{page}"

        try:
            soup = get_soup(url)
        except requests.RequestException:
            continue

        candidates = []
        for selector in ["main", "article", "#content", ".content", "body"]:
            element = soup.select_one(selector)
            if element:
                text = clean_text(element)
                if len(text) > 100:
                    candidates.append(text)

        content = max(candidates, key=len) if candidates else ""

        if query in content.lower():
            position = content.lower().find(query)
            start = max(0, position - 500)
            end = min(len(content), position + len(query) + 1000)

            matches.append({
                "volume": volume,
                "page": page,
                "excerpt": content[start:end],
                "source_url": url
            })

    return {
        "book_id": book_id,
        "query": query,
        "pages_checked": max_pages,
        "matches": matches
    }


@mcp.tool()
def get_book_metadata(book_id: str, volume: int = 1, page: int = 2):
    """
    کتاب کا تعارف، مصنف اور دستیاب اشاعتی معلومات حاصل کریں۔
    """
    result = get_book_page(book_id, volume, page)

    if "error" in result:
        return result

    return {
        "book_id": book_id,
        "volume": volume,
        "page": page,
        "information": result["text"][:7000],
        "source_url": result["source_url"]
    }


@mcp.tool()
def search_library(
    query: str,
    page: int = 1,
    max_pages: int = 3,
    limit: int = 30
):
    """
    مدرسہ فقاہت کی پوری کتابی لائبریری میں عبارت تلاش کریں۔
    نتائج میں کتاب، جلد، صفحہ، اقتباس اور اصل لنک شامل ہیں۔
    """
    query = query.strip()

    if not query:
        return {"error": "تلاش کی عبارت درج کریں۔"}

    page = max(1, page)
    max_pages = max(1, min(max_pages, 10))
    limit = max(1, min(limit, 100))

    results = []
    seen = set()
    pages_checked = 0

    for current_page in range(page, page + max_pages):
        url = f"{BASE}/search?query={quote(query)}&page={current_page}"

        try:
            soup = get_soup(url)
        except requests.RequestException as exc:
            return {
                "error": str(exc),
                "pages_checked": pages_checked,
                "results": results
            }

        pages_checked += 1

        for link in soup.find_all("a", href=True):
            href = urljoin(BASE, link["href"])

            match = re.search(r"/(\d+)/(\d+)/(\d+)(?:\?|$)", href)
            if not match:
                continue

            book_id, volume, book_page = match.groups()

            if href in seen:
                continue

            seen.add(href)

            title = link.get_text(" ", strip=True)

            # تلاش کے نتیجے کے اردگرد موجود عبارت
            container = link.parent
            for _ in range(3):
                if container and len(container.get_text(" ", strip=True)) > 100:
                    break
                if container:
                    container = container.parent

            excerpt = (
                container.get_text(" ", strip=True)
                if container else title
            )

            results.append({
                "book_id": book_id,
                "title": title,
                "volume": int(volume),
                "page": int(book_page),
                "excerpt": excerpt[:2500],
                "source_url": href
            })

            if len(results) >= limit:
                break

        if len(results) >= limit:
            break

    return {
        "query": query,
        "pages_checked": pages_checked,
        "result_count": len(results),
        "results": results
    }

if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=PORT
    )
