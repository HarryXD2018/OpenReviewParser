#!/usr/bin/env python3
"""Export a single OpenReview forum thread to JSON."""

from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import openreview


API2_BASEURL = "https://api2.openreview.net"
API1_BASEURL = "https://api.openreview.net"


REPLY_GROUPS = {
    "official_reviews": ("Official_Review", "Review"),
    "meta_reviews": ("Meta_Review", "Recommendation"),
    "official_comments": ("Official_Comment", "Public_Comment", "Comment"),
    "author_responses": ("Author_Response", "Rebuttal", "Response"),
    "decisions": ("Decision",),
}


def parse_forum_id(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme and parsed.netloc:
        query_id = parse_qs(parsed.query).get("id", [None])[0]
        if query_id:
            return query_id
        match = re.search(r"/forum/([^/?#]+)", parsed.path)
        if match:
            return match.group(1)
        raise ValueError(f"Could not find forum id in URL: {value}")
    return value.strip()


def unwrap_content_value(value: Any) -> Any:
    if isinstance(value, dict) and set(value.keys()) <= {"value", "readers", "writers", "signatures"}:
        return unwrap_content_value(value.get("value"))
    if isinstance(value, dict):
        return {key: unwrap_content_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [unwrap_content_value(item) for item in value]
    return value


def note_to_dict(note: Any) -> dict[str, Any]:
    if isinstance(note, dict):
        raw = dict(note)
    elif hasattr(note, "to_json"):
        raw = note.to_json()
    else:
        raw = {
            key: getattr(note, key)
            for key in (
                "id",
                "number",
                "forum",
                "replyto",
                "invitations",
                "invitation",
                "signatures",
                "readers",
                "writers",
                "content",
                "cdate",
                "tcdate",
                "mdate",
                "tmdate",
                "ddate",
            )
            if hasattr(note, key)
        }

    content = raw.get("content")
    if isinstance(content, dict):
        raw["content"] = {key: unwrap_content_value(value) for key, value in content.items()}
    return raw


def invitation_names(note: dict[str, Any]) -> list[str]:
    names: list[str] = []
    invitation = note.get("invitation")
    if invitation:
        names.append(invitation)
    invitations = note.get("invitations") or []
    if isinstance(invitations, list):
        names.extend(str(item) for item in invitations)
    return names


def group_replies(replies: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {key: [] for key in REPLY_GROUPS}
    grouped["other_replies"] = []

    for reply in replies:
        names = invitation_names(reply)
        matched = False
        for group_name, suffixes in REPLY_GROUPS.items():
            if any(name.endswith(suffix) or f"/-/{suffix}" in name for name in names for suffix in suffixes):
                grouped[group_name].append(reply)
                matched = True
                break
        if not matched:
            grouped["other_replies"].append(reply)

    return grouped


def make_client(api_version: int, username: str | None, password: str | None) -> Any:
    if api_version == 2:
        kwargs = {"baseurl": API2_BASEURL}
        if username and password:
            kwargs.update({"username": username, "password": password})
        return openreview.api.OpenReviewClient(**kwargs)

    kwargs = {"baseurl": API1_BASEURL}
    if username and password:
        kwargs.update({"username": username, "password": password})
    return openreview.Client(**kwargs)


def fetch_with_api2(forum_id: str, username: str | None, password: str | None) -> dict[str, Any]:
    client = make_client(2, username, password)
    submission = client.get_note(forum_id)
    replies = client.get_all_notes(forum=forum_id)
    reply_dicts = [
        note_to_dict(reply)
        for reply in replies
        if getattr(reply, "id", None) != forum_id and note_to_dict(reply).get("id") != forum_id
    ]
    reply_dicts.sort(key=lambda item: item.get("tcdate") or item.get("cdate") or 0)

    return {
        "api_version": 2,
        "forum_id": forum_id,
        "submission": note_to_dict(submission),
        "replies": reply_dicts,
        "groups": group_replies(reply_dicts),
    }


def fetch_with_api1(forum_id: str, username: str | None, password: str | None) -> dict[str, Any]:
    client = make_client(1, username, password)
    submission = client.get_note(forum_id)
    replies = client.get_notes(forum=forum_id)
    reply_dicts = [
        note_to_dict(reply)
        for reply in replies
        if getattr(reply, "id", None) != forum_id and note_to_dict(reply).get("id") != forum_id
    ]
    reply_dicts.sort(key=lambda item: item.get("tcdate") or item.get("cdate") or 0)

    return {
        "api_version": 1,
        "forum_id": forum_id,
        "submission": note_to_dict(submission),
        "replies": reply_dicts,
        "groups": group_replies(reply_dicts),
    }


def fetch_forum(forum_id: str, username: str | None, password: str | None, force_api: int | None) -> dict[str, Any]:
    if force_api == 1:
        return fetch_with_api1(forum_id, username, password)
    if force_api == 2:
        return fetch_with_api2(forum_id, username, password)

    try:
        return fetch_with_api2(forum_id, username, password)
    except Exception as api2_error:
        try:
            return fetch_with_api1(forum_id, username, password)
        except Exception as api1_error:
            raise RuntimeError(
                "Failed to fetch with both OpenReview API v2 and API v1. "
                f"API v2 error: {api2_error}. API v1 error: {api1_error}"
            ) from api1_error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", help="OpenReview forum URL or forum note id")
    parser.add_argument("--output", "-o", default=None, help="Output JSON path")
    parser.add_argument("--username", help="OpenReview username or email")
    parser.add_argument("--password", help="OpenReview password. If omitted with --username, prompts securely.")
    parser.add_argument("--api", type=int, choices=(1, 2), help="Force OpenReview API version")
    parser.add_argument("--indent", type=int, default=2, help="JSON indentation")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    forum_id = parse_forum_id(args.paper)
    password = args.password
    if args.username and password is None:
        password = getpass.getpass("OpenReview password: ")

    try:
        result = fetch_forum(forum_id, args.username, password, args.api)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    output = args.output or f"openreview_{forum_id}.json"
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=args.indent), encoding="utf-8")

    print(f"Wrote {len(result['replies'])} replies to {output_path}")
    for group_name, items in result["groups"].items():
        print(f"{group_name}: {len(items)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
