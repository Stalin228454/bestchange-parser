import json
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

IN_FILE = "result_final_all_contacts_pw403_deep.json"
OUT_FILE = "result_final_all_contacts_pw403_interactive.json"

SITE_DELAY_RANGE = (4.0, 8.0)
NAV_TIMEOUT_MS = 60_000
WAIT_AFTER_LOAD_MS = 2500

MAX_CLICK_TARGETS = 6          # сколько разных кликов пробовать
MAX_URL_VARIANTS = 18          # сколько url-вариантов открыть на домене
MAX_PAGES_LOG = 30             # ограничим лог страниц, чтобы файл не разрастался

EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
TG_HTTP_RE = re.compile(r"(https?://)?(t\.me|telegram\.me)/[^\s\"'<>]+", re.IGNORECASE)
TG_RESOLVE_RE = re.compile(r"tg://resolve\?domain=([A-Za-z0-9_]{4,64})", re.IGNORECASE)

CHALLENGE_SIGNS = (
    "checking your browser",
    "attention required",
    "verify you are human",
    "проверяем, человек ли вы",
    "captcha",
    "turnstile",
    "cloudflare",
    "ddos-guard",
    "access denied",
)

CLICK_TEXTS = [
    # RU
    "Контакты", "Контакт", "Связаться", "Поддержка", "Помощь", "Саппорт",
    "Правила", "Соглашение", "Политика", "Конфиденциальность",
    "Телеграм", "Telegram", "Чат", "Новости",
    # EN
    "Contact", "Contacts", "Support", "Help", "Feedback", "About",
    "Rules", "Agreement", "Privacy", "Policy", "Terms",
    "News", "Chat"
]

BASE_PATHS = [
    "contacts", "contact", "contact-us", "support", "help", "about",
    "feedback", "faq", "privacy", "policy", "terms", "agreement", "rules",
]

LANG_PREFIXES = ["", "ru", "en", "ua", "uk"]


def sleep_range(a: float, b: float) -> None:
    time.sleep(random.uniform(a, b))


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path: str, data: Any) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def is_challenge(html: str) -> bool:
    h = (html or "").lower()
    return any(s in h for s in CHALLENGE_SIGNS)


def normalize_tg(raw: str) -> Optional[str]:
    """
    Нормализуем телеграм ссылки, но не выкидываем t.me/https, если оно встретится.
    """
    if not raw:
        return None
    s = str(raw).strip()

    m = TG_RESOLVE_RE.search(s)
    if m:
        return f"https://t.me/{m.group(1)}"

    if s.lower().startswith("t.me/"):
        s = "https://" + s

    s = re.sub(r"^https?://telegram\.me/", "https://t.me/", s, flags=re.IGNORECASE)

    s = s.replace("&quot", "").strip()
    while s.endswith("\\"):
        s = s[:-1].strip()

    s = s.split("#", 1)[0]
    base = s.split("?", 1)[0].strip()

    if "t.me/" not in base.lower() and not base.lower().startswith("tg://"):
        return None

    base = re.sub(r"^http://", "https://", base, flags=re.IGNORECASE)

    p = urlparse(base)
    parts = [x for x in p.path.split("/") if x]
    if not parts:
        return None

    if parts[0].lower() == "s" and len(parts) >= 2:
        parts = parts[1:]

    if parts[0].lower() == "joinchat" and len(parts) >= 2:
        return f"https://t.me/joinchat/{parts[1]}"

    if parts[0].startswith("+"):
        return f"https://t.me/{parts[0]}"

    return f"https://t.me/{parts[0]}"


def extract_contacts_from_html(html: str, base_url: str) -> Tuple[Set[str], Set[str]]:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)

    emails = set(e.lower() for e in EMAIL_RE.findall(text))
    tgs: Set[str] = set()

    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        low = href.lower()

        if low.startswith("mailto:"):
            em = href.split(":", 1)[1].split("?", 1)[0].strip().lower()
            if em:
                emails.add(em)

        if "t.me/" in low or "telegram.me/" in low or low.startswith("tg://"):
            tgs.add(urljoin(base_url, href))

    for m in TG_RESOLVE_RE.finditer(html):
        tgs.add(f"https://t.me/{m.group(1)}")

    for m in TG_HTTP_RE.finditer(html):
        raw = m.group(0)
        if not raw.startswith("http"):
            raw = "https://" + raw.lstrip("/")
        tgs.add(raw)

    tg_norm = set()
    for t in tgs:
        nt = normalize_tg(t)
        if nt:
            tg_norm.add(nt)

    return emails, tg_norm


def needs_work(row: dict) -> bool:
    if not row.get("site_url"):
        return False
    emails = row.get("emails") or []
    tgs = row.get("telegrams") or []
    return (len(emails) == 0) or (len(tgs) == 0)


def build_url_variants(site_url: str) -> List[str]:
    """
    Строим варианты URL для домена:
      /contacts, /ru/contacts, /en/support ...
    Также учитываем текущий язык из site_url.
    """
    p = urlparse(site_url)
    base = f"{p.scheme}://{p.netloc}"

    out: List[str] = []
    seen = set()

    def add(u: str):
        if u not in seen:
            seen.add(u)
            out.append(u)

    # базовые варианты
    for lang in LANG_PREFIXES:
        for path in BASE_PATHS:
            if lang:
                add(f"{base}/{lang}/{path}/")
                add(f"{base}/{lang}/{path}")
            else:
                add(f"{base}/{path}/")
                add(f"{base}/{path}")

    # если текущий url уже с /ru/... то дополнительно пробуем этот же префикс
    cur_parts = [x for x in p.path.split("/") if x]
    if cur_parts:
        maybe_lang = cur_parts[0].lower()
        if maybe_lang in ("ru", "en", "ua", "uk"):
            for path in BASE_PATHS:
                add(f"{base}/{maybe_lang}/{path}/")
                add(f"{base}/{maybe_lang}/{path}")

    return out[:MAX_URL_VARIANTS]


async def goto_and_get(page, url: str) -> Dict[str, Any]:
    """
    Переход + получение html. Возвращаем статус, финальный url, html и признаки.
    """
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
        await page.wait_for_timeout(WAIT_AFTER_LOAD_MS)
        html = await page.content()
        status = resp.status if resp else None
        final_url = page.url
        challenge = is_challenge(html)
        return {"ok": True, "url": url, "final_url": final_url, "status": status, "html": html, "challenge": challenge, "error": None}
    except Exception as e:
        return {"ok": False, "url": url, "final_url": None, "status": None, "html": "", "challenge": False, "error": f"{type(e).__name__}: {e}"}


async def scroll_and_collect(page) -> None:
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    await page.wait_for_timeout(1200)


async def click_by_text(page, text: str) -> bool:
    """
    Пытаемся кликнуть по видимому элементу с данным текстом.
    Возвращаем True, если клик был выполнен (без гарантий успешной навигации).
    """
    try:
        locator = page.get_by_text(text, exact=False)
        # если нашлось много — возьмём первый
        if await locator.count() == 0:
            return False
        await locator.first.click(timeout=5000)
        await page.wait_for_timeout(1800)
        return True
    except Exception:
        return False


async def process_site_interactive(site_url: str) -> Dict[str, Any]:
    """
    Основной интерактивный проход.
    """
    from playwright.async_api import async_playwright

    emails: Set[str] = set()
    tgs: Set[str] = set()
    pages_log: List[Dict[str, Any]] = []
    steps: List[str] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            locale="ru-RU",
        )
        page = await context.new_page()

        # 1) main load
        steps.append("goto:main")
        res = await goto_and_get(page, site_url)
        pages_log.append({k: res.get(k) for k in ("url", "final_url", "status", "challenge", "error")})
        if len(pages_log) > MAX_PAGES_LOG:
            pages_log = pages_log[:MAX_PAGES_LOG]

        if not res["ok"]:
            await browser.close()
            return {"reason": "navigation_error", "error": res["error"], "emails": [], "telegrams": [], "steps": steps, "pages": pages_log}

        if res["challenge"]:
            await browser.close()
            return {"reason": "challenge_or_captcha", "error": None, "emails": [], "telegrams": [], "steps": steps, "pages": pages_log}

        e, tg = extract_contacts_from_html(res["html"], res["final_url"] or site_url)
        emails |= e
        tgs |= tg

        # 2) scroll + collect
        steps.append("scroll:bottom")
        try:
            await scroll_and_collect(page)
            html2 = await page.content()
            if is_challenge(html2):
                # если внезапно появилось — фиксируем, но не падаем
                steps.append("challenge_after_scroll")
            else:
                e2, tg2 = extract_contacts_from_html(html2, page.url)
                emails |= e2
                tgs |= tg2
        except Exception:
            steps.append("scroll_failed")

        # 3) click menu items + collect
        clicked = 0
        for txt in CLICK_TEXTS:
            if clicked >= MAX_CLICK_TARGETS:
                break
            steps.append(f"click:text:{txt}")
            ok = await click_by_text(page, txt)
            if not ok:
                steps.append(f"click_miss:{txt}")
                continue

            clicked += 1
            # после клика попробуем собрать
            try:
                html3 = await page.content()
                pages_log.append({"url": f"(after click {txt})", "final_url": page.url, "status": None, "challenge": is_challenge(html3), "error": None})
                if len(pages_log) > MAX_PAGES_LOG:
                    pages_log = pages_log[:MAX_PAGES_LOG]

                if is_challenge(html3):
                    steps.append(f"challenge_after_click:{txt}")
                    continue

                e3, tg3 = extract_contacts_from_html(html3, page.url)
                emails |= e3
                tgs |= tg3

                # и ещё раз после скролла (иногда контакты в футере на этой вкладке)
                steps.append(f"scroll_after_click:{txt}")
                await scroll_and_collect(page)
                html4 = await page.content()
                if not is_challenge(html4):
                    e4, tg4 = extract_contacts_from_html(html4, page.url)
                    emails |= e4
                    tgs |= tg4
            except Exception:
                steps.append(f"collect_failed_after_click:{txt}")

        # 4) URL variants
        variants = build_url_variants(page.url or site_url)
        steps.append(f"url_variants:{len(variants)}")
        for u in variants:
            steps.append(f"goto:variant:{u}")
            r2 = await goto_and_get(page, u)
            pages_log.append({k: r2.get(k) for k in ("url", "final_url", "status", "challenge", "error")})
            if len(pages_log) > MAX_PAGES_LOG:
                pages_log = pages_log[:MAX_PAGES_LOG]

            if not r2["ok"]:
                continue
            if r2["challenge"]:
                continue
            e5, tg5 = extract_contacts_from_html(r2["html"], r2["final_url"] or u)
            emails |= e5
            tgs |= tg5

        await browser.close()

    if emails or tgs:
        return {"reason": "ok", "error": None, "emails": sorted(emails), "telegrams": sorted(tgs), "steps": steps, "pages": pages_log}

    return {"reason": "no_contacts_found", "error": None, "emails": [], "telegrams": [], "steps": steps, "pages": pages_log}


def main():
    # resume
    if os.path.exists(OUT_FILE):
        data = load_json(OUT_FILE)
    else:
        data = load_json(IN_FILE)

    targets = [
        i for i, row in enumerate(data)
        if isinstance(row, dict)
        and needs_work(row)
        and not row.get("pw_i_attempted")
    ]

    print(f"Всего записей: {len(data)}")
    print(f"К интерактивному дожиму (нет email или tg): {len(targets)}\n")

    import asyncio

    for n, idx in enumerate(targets, start=1):
        row = data[idx]
        slug = row.get("slug") or f"#{idx}"
        name = row.get("name") or slug
        site = row["site_url"]

        print(f"[{n}/{len(targets)}] {name} -> {site}")
        sleep_range(*SITE_DELAY_RANGE)

        try:
            res = asyncio.run(process_site_interactive(site))
        except Exception as e:
            row["pw_i_attempted"] = True
            row["pw_i_ok"] = False
            row["pw_i_reason"] = "runner_exception"
            row["pw_i_error"] = f"{type(e).__name__}: {e}"
            atomic_write(OUT_FILE, data)
            print(f"  FAIL: {row['pw_i_error']}")
            continue

        row["pw_i_attempted"] = True
        row["pw_i_reason"] = res["reason"]
        row["pw_i_steps"] = res.get("steps", [])
        row["pw_i_pages"] = res.get("pages", [])

        if res.get("error"):
            row["pw_i_error"] = res["error"]
        else:
            row.pop("pw_i_error", None)

        old_emails = set(row.get("emails") or [])
        old_tgs = set(row.get("telegrams") or [])

        new_emails = set(res.get("emails") or [])
        new_tgs = set(res.get("telegrams") or [])

        merged_emails = old_emails | new_emails
        merged_tgs = old_tgs | new_tgs

        row["emails"] = sorted(merged_emails)
        row["telegrams"] = sorted(merged_tgs)

        added_emails = len(merged_emails) - len(old_emails)
        added_tgs = len(merged_tgs) - len(old_tgs)

        row["pw_i_ok"] = (added_emails > 0) or (added_tgs > 0)

        print(f"  added: +emails={added_emails}, +tg={added_tgs} | reason={row['pw_i_reason']}")

        atomic_write(OUT_FILE, data)

    print(f"\nГотово: {OUT_FILE}")
    #print("Посчитать остатки можно так:")
    #print(r'python -c "import json; d=json.load(open(\'%s\',encoding=\'utf-8\')); print(\'Без email\',sum(1 for r in d if not r.get(\'emails\'))); print(\'Без tg\',sum(1 for r in d if not r.get(\'telegrams\'))); print(\'Без email и tg\',sum(1 for r in d if not r.get(\'emails\') and not r.get(\'telegrams\')))"' % OUT_FILE)


if __name__ == "__main__":
    main()
