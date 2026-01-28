import csv
import json
import os

# ВХОД: поменяй, если у тебя финал называется иначе
IN_FILE = "result_final_all_contacts_pw403_interactive.json"

OUT_DIR = "export"
CSV_FILE = os.path.join(OUT_DIR, "exchangers_contacts.csv")
TXT_FILE = os.path.join(OUT_DIR, "exchangers_contacts.txt")
JSON_FILE = os.path.join(OUT_DIR, "exchangers_contacts_min.json")


def safe_list(x):
    return x if isinstance(x, list) else []


def join_list(items):
    items = [str(i).strip() for i in safe_list(items) if str(i).strip()]
    return " | ".join(items)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    with open(IN_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Мини-JSON (только нужные поля)
    min_items = []
    for r in data:
        if not isinstance(r, dict):
            continue
        min_items.append({
            "name": r.get("name"),
            "slug": r.get("slug"),
            "bestchange_url": r.get("bestchange_url"),
            "site_url": r.get("site_url"),
            "emails": safe_list(r.get("emails")),
            "telegrams": safe_list(r.get("telegrams")),
        })

    # Сортировка: сначала те, у кого есть контакты, потом пустые; внутри по name
    def has_contacts(x):
        return bool(x.get("emails")) or bool(x.get("telegrams"))

    min_items.sort(key=lambda x: (
        0 if has_contacts(x) else 1,
        (x.get("name") or "").lower(),
        (x.get("slug") or "").lower()
    ))

    with open(JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(min_items, f, ensure_ascii=False, indent=2)

    # CSV для Excel
    with open(CSV_FILE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Name", "Slug", "Site URL", "BestChange URL", "Emails", "Telegrams"])
        for r in min_items:
            w.writerow([
                r.get("name") or "",
                r.get("slug") or "",
                r.get("site_url") or "",
                r.get("bestchange_url") or "",
                join_list(r.get("emails")),
                join_list(r.get("telegrams")),
            ])

    # TXT “человекочитаемый”
    with open(TXT_FILE, "w", encoding="utf-8") as f:
        for i, r in enumerate(min_items, start=1):
            name = r.get("name") or r.get("slug") or f"#{i}"
            f.write(f"{i}. {name}\n")
            if r.get("site_url"):
                f.write(f"   Site: {r['site_url']}\n")
            if r.get("bestchange_url"):
                f.write(f"   BestChange: {r['bestchange_url']}\n")

            emails = safe_list(r.get("emails"))
            tgs = safe_list(r.get("telegrams"))

            f.write(f"   Emails ({len(emails)}):\n")
            if emails:
                for e in emails:
                    f.write(f"     - {e}\n")
            else:
                f.write("     - (none)\n")

            f.write(f"   Telegrams ({len(tgs)}):\n")
            if tgs:
                for t in tgs:
                    f.write(f"     - {t}\n")
            else:
                f.write("     - (none)\n")

            f.write("\n")

    # Короткая сводка
    total = len(min_items)
    no_email = sum(1 for r in min_items if not r.get("emails"))
    no_tg = sum(1 for r in min_items if not r.get("telegrams"))
    no_both = sum(1 for r in min_items if not r.get("emails") and not r.get("telegrams"))

    print("Готово!")
    print("Файлы сохранены в папку:", OUT_DIR)
    print(" -", CSV_FILE)
    print(" -", TXT_FILE)
    print(" -", JSON_FILE)
    print(f"\nСтатистика: всего={total}, без email={no_email}, без tg={no_tg}, без обоих={no_both}")


if __name__ == "__main__":
    main()
