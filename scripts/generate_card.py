#!/usr/bin/env python3
"""Generate the A2A v1.0 Agent Card, agents.json catalog and Actor snapshot for GLEIF Company & LEI Scraper.

Reads the public Apify Store API (no key required):
    GET https://api.apify.com/v2/acts/benthepythondev~gleif-lei-scraper

Usage:
    python3 scripts/generate_card.py --write
    python3 scripts/generate_card.py --check

--write regenerates data/gleif-lei-scraper-actor.json, agent-card.json and agents.json.
--check compares live Store metadata with the committed files and exits non-zero on drift.
Use --base-url (or A2A_PUBLIC_URL) to change the deployment origin baked into the files.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "data" / "gleif-lei-scraper-actor.json"
CARD_PATH = ROOT / "agent-card.json"
AGENTS_PATH = ROOT / "agents.json"

ACTOR_OWNER = "benthepythondev"
ACTOR_NAME = "gleif-lei-scraper"
ACTOR_API_URL = f"https://api.apify.com/v2/acts/{ACTOR_OWNER}~{ACTOR_NAME}"
ACTOR_PRODUCT_URL = f"https://apify.com/{ACTOR_OWNER}/{ACTOR_NAME}"
PROVIDER_ORG = "benthepythondev"
PROVIDER_URL = f"https://apify.com/{ACTOR_OWNER}"
REPO_URL = "https://github.com/benthepythondev00/apify-gleif-lei-scraper-a2a"
DEFAULT_BASE_URL = "https://apify-gleif-lei-scraper-a2a.example.com"
A2A_PATH = "/a2a"
CARD_VERSION = "1.0.0"

SKILL_SEARCH_ID = "gleif.search_entities"
SKILL_SUMMARY_ID = "gleif.entity_summary"

MAX_SEARCH_TERMS = 50
MAX_SEARCH_TERM_LENGTH = 200
MIN_MAX_PER_TERM = 1
MAX_MAX_PER_TERM = 200
DEFAULT_MAX_PER_TERM = 25
DEFAULT_SEARCH_TERM = "Apple Inc"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_json(url: str) -> dict:
    request = urllib.request.Request(
        url,
        method="GET",
        headers={"Accept": "application/json", "User-Agent": "gleif-lei-a2a-generator/1.0", "X-IE-Probe": "1"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_actor() -> dict:
    payload = _fetch_json(ACTOR_API_URL)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("name") != ACTOR_NAME:
        raise RuntimeError(f"unexpected Apify Store response for {ACTOR_API_URL}")
    return data


def _current_pricing(actor: dict) -> dict:
    infos = actor.get("pricingInfos") or []
    if not infos:
        return {"model": "UNKNOWN", "events": []}
    current = infos[-1]
    events = []
    for key, event in (current.get("pricingPerEvent") or {}).get("actorChargeEvents", {}).items():
        tiered = event.get("eventTieredPricingUsd") or {}
        free_tier = tiered.get("FREE") or {}
        price = free_tier.get("tieredEventPriceUsd")
        if price is None:
            price = event.get("eventPriceUsd")
        events.append(
            {
                "key": key,
                "title": event.get("eventTitle") or key,
                "description": event.get("eventDescription") or "",
                "price_usd_free": price,
                "primary": bool(event.get("isPrimaryEvent")),
                "one_time": bool(event.get("isOneTimeEvent")),
            }
        )
    events.sort(key=lambda e: (not e["one_time"], e["key"]))
    return {"model": current.get("pricingModel") or "UNKNOWN", "events": events}


def _latest_version(actor: dict) -> str:
    latest = (actor.get("taggedBuilds") or {}).get("latest") or {}
    build = str(latest.get("buildNumber") or "").strip()
    if build and build.count(".") == 2:
        return build
    return CARD_VERSION


def _example_input(actor: dict) -> dict:
    raw = (actor.get("exampleRunInput") or {}).get("body") or "{}"
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}
    return parsed if isinstance(parsed, dict) else {}


def snapshot_from_actor(actor: dict) -> dict:
    stats = actor.get("stats") or {}
    return {
        "actor": f"{ACTOR_OWNER}/{ACTOR_NAME}",
        "actor_id": actor.get("id"),
        "name": actor.get("name"),
        "title": actor.get("title"),
        "username": actor.get("username"),
        "description": actor.get("description"),
        "categories": actor.get("categories") or [],
        "picture_url": actor.get("pictureUrl") or "",
        "store_url": ACTOR_PRODUCT_URL,
        "version": _latest_version(actor),
        "pricing": _current_pricing(actor),
        "example_input": _example_input(actor),
        "stats": {
            "total_runs": stats.get("totalRuns"),
            "total_users": stats.get("totalUsers"),
            "users_30d": stats.get("totalUsers30Days"),
        },
        "generated_at": _now(),
    }


def _input_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "searchTerms": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": MAX_SEARCH_TERM_LENGTH},
                "maxItems": MAX_SEARCH_TERMS,
                "default": [DEFAULT_SEARCH_TERM],
                "description": (
                    "Company names or 20-character LEI codes to look up in GLEIF, up to 50 entries of at most "
                    "200 characters each. A term matching the LEI pattern (20 letters or digits) is used as an "
                    "exact LEI lookup; any other term is a full-text company search. Omitted, blank or an "
                    "empty array uses Apple Inc, matching the Actor default. Duplicate terms are removed."
                ),
            },
            "maxPerTerm": {
                "type": "integer",
                "minimum": MIN_MAX_PER_TERM,
                "maximum": MAX_MAX_PER_TERM,
                "default": DEFAULT_MAX_PER_TERM,
                "description": (
                    "Maximum number of legal-entity records returned per search term, 1 to 200. Default 25."
                ),
            },
        },
        "additionalProperties": False,
        "required": [],
    }


def _search_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "description": (
                        "One GLEIF legal-entity row with fields lei, legal_name, other_names, status, "
                        "jurisdiction, category, sub_category, legal_form_code, legal_form_other, "
                        "registered_as, legal_address, headquarters_address, registration_status, "
                        "initial_registration_date, last_update_date, next_renewal_date, managing_lou, "
                        "validation_sources, bic, expiration_date, url and query. Addresses are objects with "
                        "lines, city, region, country and postal_code."
                    ),
                },
            },
            "runId": {"type": "string"},
            "datasetId": {"type": "string"},
            "source": {"type": "string"},
            "note": {"type": "string"},
        },
    }


def _summary_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {"type": "array", "items": {"type": "object"}},
            "summary": {
                "type": "object",
                "properties": {
                    "entity_count": {"type": "integer"},
                    "unique_lei_count": {"type": "integer"},
                    "active_count": {"type": "integer"},
                    "jurisdiction_count": {"type": "integer"},
                    "by_status": {"type": "object"},
                    "by_jurisdiction": {"type": "object"},
                    "by_category": {"type": "object"},
                    "by_registration_status": {"type": "object"},
                    "by_legal_form_code": {"type": "object"},
                    "by_legal_country": {"type": "object"},
                    "by_headquarters_country": {"type": "object"},
                    "with_legal_name_count": {"type": "integer"},
                    "with_legal_address_count": {"type": "integer"},
                    "with_headquarters_address_count": {"type": "integer"},
                    "with_other_names_count": {"type": "integer"},
                    "with_bic_count": {"type": "integer"},
                    "with_managing_lou_count": {"type": "integer"},
                    "with_registered_as_count": {"type": "integer"},
                    "with_initial_registration_date_count": {"type": "integer"},
                    "with_last_update_date_count": {"type": "integer"},
                    "with_next_renewal_date_count": {"type": "integer"},
                    "earliest_initial_registration_date": {"type": ["string", "null"]},
                    "latest_initial_registration_date": {"type": ["string", "null"]},
                    "earliest_last_update_date": {"type": ["string", "null"]},
                    "latest_last_update_date": {"type": ["string", "null"]},
                    "earliest_next_renewal_date": {"type": ["string", "null"]},
                    "latest_next_renewal_date": {"type": ["string", "null"]},
                    "note": {"type": "string"},
                },
            },
            "runId": {"type": "string"},
            "datasetId": {"type": "string"},
            "source": {"type": "string"},
            "note": {"type": "string"},
        },
    }


def _skills() -> list[dict]:
    return [
        {
            "id": SKILL_SEARCH_ID,
            "name": "Search GLEIF legal entities by company name or LEI code",
            "description": (
                "Search the public GLEIF LEI-records API through the Apify Actor and return one structured row "
                "per legal entity. Maps directly to the Apify Actor input schema: searchTerms (company names "
                "or 20-character LEI codes, up to 50 entries, default Apple Inc) and maxPerTerm (1 to 200 "
                "records per term, default 25). LEIs are detected automatically. Rows carry lei, legal_name, "
                "other_names, status, jurisdiction, category, sub_category, legal_form_code, "
                "legal_form_other, registered_as, legal_address, headquarters_address, registration_status, "
                "initial_registration_date, last_update_date, next_renewal_date, managing_lou, "
                "validation_sources, bic, expiration_date, url and query."
            ),
            "tags": [
                "gleif",
                "lei",
                "legal-entity",
                "kyc",
                "aml",
                "due-diligence",
                "company-data",
                "compliance",
                "business-data",
                "apify",
            ],
            "examples": [
                "Look up LEI HWUPKR0MPOU8FGXBT394",
                "Search GLEIF for Apple Inc and Volkswagen AG, 10 per term",
                "{\"searchTerms\": [\"Apple Inc\"], \"maxPerTerm\": 25}",
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
        {
            "id": SKILL_SUMMARY_ID,
            "name": "Summarize GLEIF legal-entity results by status, jurisdiction, legal form and country",
            "description": (
                "Run the same GLEIF search and return deterministic aggregates computed only from the returned "
                "rows: entity_count, unique_lei_count, active_count, jurisdiction_count, counts by status, "
                "jurisdiction, category, registration status, legal form code, legal-address country and "
                "headquarters country, coverage counts for names, addresses, other names, BICs, managing "
                "LOUs, registered-as numbers and registration dates, plus the earliest and latest initial "
                "registration, last update and next renewal dates. No figure is estimated or invented."
            ),
            "tags": [
                "gleif",
                "lei",
                "legal-entity",
                "statistics",
                "kyc",
                "aml",
                "compliance",
                "jurisdiction",
                "apify",
            ],
            "examples": [
                "Summarize GLEIF entities for Apple Inc",
                "LEI stats for Volkswagen AG and Siemens AG, 50 per term",
                "{\"skill\": \"gleif.entity_summary\", \"searchTerms\": [\"Apple Inc\"], \"maxPerTerm\": 25}",
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
    ]


def build_card(snapshot: dict, base_url: str) -> dict:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    card = {
        "name": snapshot["title"],
        "description": snapshot["description"],
        "supportedInterfaces": [
            {"url": clean + A2A_PATH, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
        ],
        "provider": {"organization": PROVIDER_ORG, "url": PROVIDER_URL},
        "version": snapshot["version"],
        "documentationUrl": snapshot["store_url"],
        "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
        "defaultInputModes": ["application/json", "text/plain"],
        "defaultOutputModes": ["application/json", "text/plain"],
        "skills": _skills(),
    }
    if snapshot.get("picture_url"):
        card["iconUrl"] = snapshot["picture_url"]
    return card


def build_agents(snapshot: dict, base_url: str) -> list[dict]:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    input_schema = _input_schema()
    return [
        {
            "name": snapshot["title"],
            "description": snapshot["description"],
            "url": clean + A2A_PATH,
            "version": snapshot["version"],
            "capabilities": [
                {
                    "name": "search_entities",
                    "description": (
                        "Search the public GLEIF LEI-records API and return legal-entity rows with LEI, legal "
                        "name, status, jurisdiction, legal form, registered and headquarters addresses and "
                        "registration dates."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _search_output_schema(),
                },
                {
                    "name": "entity_summary",
                    "description": (
                        "Aggregate returned GLEIF legal-entity rows by status, jurisdiction, category, "
                        "registration status, legal form and country, with coverage counts and date ranges."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _summary_output_schema(),
                },
            ],
            "authentication": {"type": "none"},
            "logo_url": snapshot.get("picture_url", ""),
            "agent_card_url": clean + "/.well-known/agent-card.json",
            "documentation_url": snapshot["store_url"],
        }
    ]


def _dump(path: pathlib.Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _stable_snapshot(snapshot: dict) -> dict:
    data = copy.deepcopy(snapshot)
    data.pop("generated_at", None)
    data.pop("stats", None)
    return data


def _committed_base_url() -> str:
    if CARD_PATH.is_file():
        try:
            card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
            url = (card.get("supportedInterfaces") or [{}])[0].get("url") or ""
            if url.endswith(A2A_PATH):
                return url[: -len(A2A_PATH)]
        except ValueError:
            pass
    return os.environ.get("A2A_PUBLIC_URL") or DEFAULT_BASE_URL


def write_all(base_url: str | None = None) -> dict:
    base = (base_url or os.environ.get("A2A_PUBLIC_URL") or _committed_base_url()).rstrip("/")
    snapshot = snapshot_from_actor(fetch_actor())
    _dump(SNAPSHOT_PATH, snapshot)
    _dump(CARD_PATH, build_card(snapshot, base))
    _dump(AGENTS_PATH, build_agents(snapshot, base))
    return snapshot


def check(base_url: str | None = None) -> tuple[bool, str]:
    base = (base_url or _committed_base_url()).rstrip("/")
    live = snapshot_from_actor(fetch_actor())
    committed = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    agents = json.loads(AGENTS_PATH.read_text(encoding="utf-8"))

    problems = []
    if _stable_snapshot(live) != _stable_snapshot(committed):
        for key in sorted(set(_stable_snapshot(live)) | set(_stable_snapshot(committed))):
            if _stable_snapshot(live).get(key) != _stable_snapshot(committed).get(key):
                problems.append(f"snapshot field drift: {key}")
    if card != build_card(live, base):
        problems.append("agent-card.json does not match live Store metadata")
    if agents != build_agents(live, base):
        problems.append("agents.json does not match live Store metadata")
    if problems:
        return False, "FAILED: " + "; ".join(problems)
    return True, (
        f"ok: {live['title']} v{live['version']} matches the committed snapshot, "
        f"agent-card.json and agents.json (base {base})"
    )


def validate_card(card: dict) -> list[str]:
    errors = []
    for field in ("name", "description", "version"):
        if not isinstance(card.get(field), str) or not card[field].strip():
            errors.append(f"missing required field: {field}")
    interfaces = card.get("supportedInterfaces")
    if not isinstance(interfaces, list) or not interfaces:
        errors.append("supportedInterfaces must be a non-empty array")
    else:
        first = interfaces[0]
        if not isinstance(first, dict):
            errors.append("supportedInterfaces[0] must be an object")
        else:
            if not str(first.get("url", "")).startswith("https://"):
                errors.append("supportedInterfaces[0].url must be an https URL")
            if first.get("protocolBinding") != "JSONRPC":
                errors.append("supportedInterfaces[0].protocolBinding must be JSONRPC")
            if first.get("protocolVersion") != "1.0":
                errors.append("supportedInterfaces[0].protocolVersion must be 1.0")
    provider = card.get("provider")
    if not isinstance(provider, dict) or not provider.get("organization") or not provider.get("url"):
        errors.append("provider.organization and provider.url are required")
    caps = card.get("capabilities")
    if not isinstance(caps, dict) or not all(
        isinstance(caps.get(k), bool) for k in ("streaming", "pushNotifications", "extendedAgentCard")
    ):
        errors.append("capabilities must declare streaming, pushNotifications and extendedAgentCard booleans")
    for mode_field in ("defaultInputModes", "defaultOutputModes"):
        modes = card.get(mode_field)
        if not isinstance(modes, list) or not modes:
            errors.append(f"{mode_field} must be a non-empty array")
    skills = card.get("skills")
    if not isinstance(skills, list) or not skills:
        errors.append("skills must be a non-empty array")
    else:
        for idx, skill in enumerate(skills):
            if not isinstance(skill, dict):
                errors.append(f"skills[{idx}] must be an object")
                continue
            for key in ("id", "name", "description", "tags"):
                if not skill.get(key):
                    errors.append(f"skills[{idx}].{key} is required")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate A2A discovery files for GLEIF Company & LEI Scraper")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate the committed files from the live Store API")
    mode.add_argument("--check", action="store_true", help="verify the committed files match the live Store API")
    parser.add_argument(
        "--base-url", default=None, help="public deployment origin (default from agent-card.json or A2A_PUBLIC_URL)"
    )
    args = parser.parse_args(argv)

    if args.check:
        ok, message = check(args.base_url)
        print(message)
        return 0 if ok else 1

    snapshot = write_all(args.base_url)
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    errors = validate_card(card)
    if errors:
        print("generated card failed validation: " + "; ".join(errors))
        return 1
    print(
        f"wrote agent-card.json, agents.json and data/gleif-lei-scraper-actor.json for "
        f"{snapshot['title']} (v{snapshot['version']}, {len(card['skills'])} skills)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
