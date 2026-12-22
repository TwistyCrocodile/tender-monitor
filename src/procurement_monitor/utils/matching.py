from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


def first_matched_keyword(text: str, keywords: list[str]) -> str | None:
    normalized_text = text.casefold()
    for keyword in keywords:
        if keyword.casefold() in normalized_text:
            return keyword
    return None


@dataclass(frozen=True)
class CustomerMatch:
    customer_id: str
    reason: str
    matched_value: str
    match_type: str


def monitored_customer_search_terms(customer: dict[str, Any]) -> list[str]:
    terms: list[str] = []
    for value in [*customer.get("bins", []), *customer.get("name_variants", [])]:
        if not isinstance(value, str) or not value.strip():
            continue
        if len(_normalize_words(value).split()) == 1 and not value.strip().isdigit():
            continue
        if value.casefold() in {term.casefold() for term in terms}:
            continue
        terms.append(value.strip())
    return terms


def match_monitored_customer(
    customer: dict[str, Any],
    *,
    customer_name: str | None = None,
    organizer_name: str | None = None,
    customer_bin: str | None = None,
    organizer_bin: str | None = None,
    fallback_text: str | None = None,
) -> CustomerMatch | None:
    customer_id = str(customer.get("id") or "")
    bins = [str(value).strip() for value in customer.get("bins", []) if str(value).strip()]

    for label, value in [
        ("Customer BIN", customer_bin),
        ("Organizer BIN", organizer_bin),
    ]:
        matched_bin = _match_bin(value, bins)
        if matched_bin:
            return CustomerMatch(customer_id, f"{label}: {matched_bin}", matched_bin, "bin")

    full_variants, abbreviation_variants = _split_name_variants(customer.get("name_variants", []))
    for label, value in [
        ("Customer", customer_name),
        ("Organizer", organizer_name),
    ]:
        matched_name = _match_name(value, full_variants)
        if matched_name:
            return CustomerMatch(customer_id, f"{label}: {matched_name}", matched_name, "name")

    if fallback_text:
        matched_name = _match_name(fallback_text, full_variants)
        if matched_name:
            return CustomerMatch(customer_id, f"Keyword: {matched_name}", matched_name, "keyword")
        matched_abbreviation = _match_abbreviation(fallback_text, abbreviation_variants)
        if matched_abbreviation:
            return CustomerMatch(customer_id, f"Keyword: {matched_abbreviation}", matched_abbreviation, "keyword")

    return None


def _match_bin(value: str | None, bins: list[str]) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D+", "", str(value))
    for bin_value in bins:
        if digits == bin_value:
            return bin_value
    return None


def _split_name_variants(values: Any) -> tuple[list[str], list[str]]:
    full: list[str] = []
    abbreviations: list[str] = []
    for value in values if isinstance(values, list) else []:
        if not isinstance(value, str) or not value.strip():
            continue
        target = abbreviations if len(_normalize_words(value).split()) == 1 else full
        target.append(value.strip())
    return full, abbreviations


def _match_name(value: str | None, variants: list[str]) -> str | None:
    if not value:
        return None
    normalized_value = _normalize_company_text(value)
    for variant in variants:
        if _normalize_company_text(variant) in normalized_value:
            return variant
    return None


def _match_abbreviation(value: str | None, variants: list[str]) -> str | None:
    if not value:
        return None
    normalized_value = _normalize_words(value)
    for variant in variants:
        normalized_variant = _normalize_words(variant)
        if re.search(rf"(?<!\w){re.escape(normalized_variant)}(?!\w)", normalized_value):
            return variant
    return None


def _normalize_company_text(value: str) -> str:
    words = _normalize_words(value)
    words = re.sub(r"(?<!\w)(ао|акционерное общество)(?!\w)", " ", words)
    return " ".join(words.split())


def _normalize_words(value: str) -> str:
    normalized = value.casefold().replace("ё", "е").replace("қ", "к")
    normalized = re.sub(r"[\"'«»“”„`]+", " ", normalized)
    normalized = re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE)
    return " ".join(normalized.split())
