#!/usr/bin/env python3
"""Validate the public HaemDaily UK feed before a clinician merges a PR."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEED = ROOT / "feed.json"

# The public feed repository intentionally contains no separate schema file.
# Keep the contract embedded here so this validator remains a standalone file.
EMBEDDED_SCHEMA = json.loads(r'''{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://haemdaily.uk/schema/feed.schema.json",
  "title": "HaemDaily UK feed",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "last_updated",
    "daily_briefings",
    "exam_questions"
  ],
  "properties": {
    "schema_version": {
      "const": 1
    },
    "last_updated": {
      "type": "string",
      "format": "date"
    },
    "daily_briefings": {
      "type": "array",
      "minItems": 1,
      "items": {
        "$ref": "#/$defs/dailyBriefing"
      }
    },
    "exam_questions": {
      "type": "array",
      "minItems": 1,
      "items": {
        "$ref": "#/$defs/examQuestion"
      }
    }
  },
  "$defs": {
    "dailyBriefing": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "date",
        "topic",
        "title",
        "one_line_summary",
        "pico",
        "evidence_summary",
        "uk_applicability",
        "nice_bsh_note",
        "clinical_bottom_line",
        "source"
      ],
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[a-z0-9][a-z0-9-]{3,80}$"
        },
        "date": {
          "type": "string",
          "format": "date"
        },
        "topic": {
          "type": "string",
          "minLength": 2,
          "maxLength": 80
        },
        "title": {
          "type": "string",
          "minLength": 8,
          "maxLength": 180
        },
        "one_line_summary": {
          "type": "string",
          "minLength": 20,
          "maxLength": 320
        },
        "pico": {
          "$ref": "#/$defs/pico"
        },
        "evidence_summary": {
          "type": "array",
          "minItems": 2,
          "maxItems": 6,
          "items": {
            "type": "string",
            "minLength": 20,
            "maxLength": 600
          }
        },
        "uk_applicability": {
          "type": "string",
          "minLength": 30,
          "maxLength": 800
        },
        "nice_bsh_note": {
          "type": "string",
          "minLength": 10,
          "maxLength": 500
        },
        "clinical_bottom_line": {
          "type": "string",
          "minLength": 20,
          "maxLength": 500
        },
        "source": {
          "$ref": "#/$defs/source"
        },
        "youtube_video_id": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^[A-Za-z0-9_-]{11}$"
        }
      }
    },
    "pico": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "population",
        "intervention",
        "comparison",
        "outcome"
      ],
      "properties": {
        "population": {
          "type": "string",
          "minLength": 5,
          "maxLength": 300
        },
        "intervention": {
          "type": "string",
          "minLength": 3,
          "maxLength": 300
        },
        "comparison": {
          "type": "string",
          "minLength": 3,
          "maxLength": 300
        },
        "outcome": {
          "type": "string",
          "minLength": 3,
          "maxLength": 300
        }
      }
    },
    "source": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "type",
        "title",
        "citation",
        "url",
        "published"
      ],
      "properties": {
        "type": {
          "type": "string",
          "enum": [
            "guideline",
            "rct",
            "systematic_review",
            "meta_analysis",
            "cohort",
            "other"
          ]
        },
        "title": {
          "type": "string",
          "minLength": 8,
          "maxLength": 240
        },
        "citation": {
          "type": "string",
          "minLength": 10,
          "maxLength": 400
        },
        "doi": {
          "type": [
            "string",
            "null"
          ],
          "pattern": "^10\\.[0-9]{4,9}/\\S+$"
        },
        "url": {
          "type": "string",
          "format": "uri",
          "pattern": "^https://"
        },
        "published": {
          "type": "string",
          "format": "date"
        }
      }
    },
    "examQuestion": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "domain",
        "exam_level",
        "stem",
        "options",
        "correct_option_index",
        "explanation",
        "source_url",
        "source_citation"
      ],
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[a-z0-9][a-z0-9-]{3,80}$"
        },
        "domain": {
          "type": "string",
          "minLength": 3,
          "maxLength": 80
        },
        "exam_level": {
          "type": "string",
          "enum": [
            "FRCPath Part 1",
            "FRCPath Part 2"
          ]
        },
        "stem": {
          "type": "string",
          "minLength": 30,
          "maxLength": 1500
        },
        "options": {
          "type": "array",
          "minItems": 5,
          "maxItems": 5,
          "items": {
            "type": "string",
            "minLength": 4,
            "maxLength": 300
          }
        },
        "correct_option_index": {
          "type": "integer",
          "minimum": 0,
          "maximum": 4
        },
        "explanation": {
          "type": "string",
          "minLength": 30,
          "maxLength": 1500
        },
        "source_url": {
          "type": "string",
          "format": "uri",
          "pattern": "^https://"
        },
        "source_citation": {
          "type": "string",
          "minLength": 10,
          "maxLength": 400
        }
      }
    }
  }
}''')
USER_AGENT = "HaemDaily-Feed-Validator/1.0 (+https://haemdaily.uk)"
DOI_RE = re.compile(r"^10\.[0-9]{4,9}/\S+$")


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def schema_errors(feed: Any, schema: Any) -> list[str]:
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError:
        return [
            "The jsonschema package is not installed. Run "
            '`python -m pip install "jsonschema[format]"`.'
        ]

    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = []
    for error in sorted(validator.iter_errors(feed), key=lambda item: list(item.path)):
        location = "/".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append(f"{location}: {error.message}")
    return errors


def duplicate_errors(briefings: list[dict[str, Any]], questions: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []

    briefing_ids = [item.get("id") for item in briefings if isinstance(item.get("id"), str)]
    for item_id, count in Counter(briefing_ids).items():
        if count > 1:
            errors.append(f"Duplicate briefing id: {item_id}")

    question_ids = [item.get("id") for item in questions if isinstance(item.get("id"), str)]
    for item_id, count in Counter(question_ids).items():
        if count > 1:
            errors.append(f"Duplicate exam question id: {item_id}")

    dois: list[str] = []
    for briefing in briefings:
        source = briefing.get("source")
        if not isinstance(source, dict):
            continue
        doi = source.get("doi")
        if doi is None:
            continue
        if not isinstance(doi, str):
            errors.append(f"{briefing.get('id', '<unknown>')}: DOI must be a string or null")
            continue
        cleaned = doi.strip().lower()
        if not DOI_RE.match(cleaned):
            errors.append(f"{briefing.get('id', '<unknown>')}: invalid DOI syntax: {doi}")
            continue
        dois.append(cleaned)
    for doi, count in Counter(dois).items():
        if count > 1:
            errors.append(f"Duplicate DOI in briefings: {doi}")

    return errors


def source_urls(feed: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for briefing in feed.get("daily_briefings", []):
        source = briefing.get("source", {})
        url = source.get("url")
        if isinstance(url, str):
            urls.append(url)
    for question in feed.get("exam_questions", []):
        url = question.get("source_url")
        if isinstance(url, str):
            urls.append(url)
    return sorted(set(urls))


def dois(feed: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for briefing in feed.get("daily_briefings", []):
        source = briefing.get("source", {})
        doi = source.get("doi")
        if isinstance(doi, str):
            values.append(doi.strip())
    return sorted(set(values))


def http_status(url: str, timeout: int = 25) -> int:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )
    with urlopen(request, timeout=timeout) as response:
        response.read(512)
        return int(response.status)


def acceptable_url_status(url: str, status: int) -> bool:
    if status == 200:
        return True
    if status == 203 and urlparse(url).hostname == "pubmed.ncbi.nlm.nih.gov":
        return True
    return False


def check_links(feed: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for url in source_urls(feed):
        try:
            status = http_status(url)
        except HTTPError as error:
            errors.append(f"Link check failed for {url}: HTTP {error.code}")
            continue
        except (URLError, TimeoutError, OSError) as error:
            errors.append(f"Link check failed for {url}: {error}")
            continue
        if not acceptable_url_status(url, status):
            errors.append(f"Link check failed for {url}: HTTP {status}")
        else:
            print(f"[OK] {status} {url}")

    for doi in dois(feed):
        api_url = f"https://api.crossref.org/works/{quote(doi, safe='/')}"
        try:
            status = http_status(api_url)
        except HTTPError as error:
            errors.append(f"DOI lookup failed for {doi}: HTTP {error.code}")
            continue
        except (URLError, TimeoutError, OSError) as error:
            errors.append(f"DOI lookup failed for {doi}: {error}")
            continue
        if status != 200:
            errors.append(f"DOI lookup failed for {doi}: HTTP {status}")
        else:
            print(f"[OK] {status} DOI {doi}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", type=Path, default=DEFAULT_FEED)
    parser.add_argument(
        "--schema",
        type=Path,
        default=None,
        help="Optional external schema path; defaults to the embedded schema.",
    )
    parser.add_argument(
        "--check-links",
        action="store_true",
        help="Resolve every source URL and verify every DOI with Crossref.",
    )
    args = parser.parse_args()

    try:
        feed = load_json(args.feed)
        schema = load_json(args.schema) if args.schema else EMBEDDED_SCHEMA
    except (OSError, json.JSONDecodeError) as error:
        print(f"[FAIL] Could not read feed or schema: {error}", file=sys.stderr)
        return 1

    errors = schema_errors(feed, schema)
    if isinstance(feed, dict):
        briefings = feed.get("daily_briefings", [])
        questions = feed.get("exam_questions", [])
        if isinstance(briefings, list) and isinstance(questions, list):
            errors.extend(duplicate_errors(briefings, questions))
    else:
        errors.append("Feed root must be a JSON object.")

    if errors:
        for error in errors:
            print(f"[FAIL] {error}", file=sys.stderr)
        print(f"\n{len(errors)} validation error(s).", file=sys.stderr)
        return 1

    print(
        f"[OK] Schema valid: {len(feed['daily_briefings'])} briefings, "
        f"{len(feed['exam_questions'])} exam questions."
    )
    print("[OK] No duplicate briefing IDs, question IDs or briefing DOIs.")

    if args.check_links:
        link_errors = check_links(feed)
        if link_errors:
            for error in link_errors:
                print(f"[FAIL] {error}", file=sys.stderr)
            print(f"\n{len(link_errors)} link error(s).", file=sys.stderr)
            return 1
        print("[OK] All source URLs and DOI lookups resolved.")
    else:
        print("[SKIP] Network link checks not requested; use --check-links in CI.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
