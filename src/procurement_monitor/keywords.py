# Sample configuration: replace these lists with your own search topics and customers.
BASE_SEARCH_KEYWORDS = [
    "офисная мебель",
    "канцелярские товары",
    "компьютерное оборудование",
    "система складского учета",
]

CUSTOMER_KEYWORDS = [
    "школа",
    "библиотека",
]

# Fictional customer. The BIN (business identification number) is a placeholder.
MONITORED_CUSTOMERS = [
    {
        "id": "example-customer",
        "display_name": "Пример Қала Сервис",
        "bins": ["000000000000"],
        "name_variants": [
            "ПКС",
            "Пример Кала Сервис",
            "Пример Қала Сервис",
            "АО Пример Кала Сервис",
            "АО Пример Қала Сервис",
        ],
    }
]


def _with_yo_variants(keywords: list[str]) -> list[str]:
    expanded: list[str] = []
    seen: set[str] = set()

    for keyword in keywords:
        for variant in _yo_variants(keyword):
            normalized = variant.casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            expanded.append(variant)

    return expanded


def _yo_variants(keyword: str) -> list[str]:
    variants = [keyword]
    if "учета" in keyword:
        variants.append(keyword.replace("учета", "учёта"))
    if "учёта" in keyword:
        variants.append(keyword.replace("учёта", "учета"))
    return variants


SEARCH_KEYWORDS = _with_yo_variants(BASE_SEARCH_KEYWORDS)
