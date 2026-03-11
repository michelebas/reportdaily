#!/usr/bin/env python3
"""Generate a daily timesheet report from ServiceNow tickets.

This script retrieves tickets from the ServiceNow `incident` and `sc_req_item`
tables for the current authenticated user, groups them by category/subcategory,
then writes both a text report and a CSV export for today's work.
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import sys
from collections import defaultdict
from typing import Dict, List, Tuple

import requests
from requests.auth import HTTPBasicAuth

SERVICENOW_BASE_URL = "https://micdl.service-now.com"
COMMON_FIELDS = "number,short_description,category,subcategory,state,sys_updated_on"
REQUEST_TIMEOUT_SECONDS = 30


Ticket = Dict[str, str]
GroupedTickets = Dict[str, Dict[str, List[Ticket]]]


def _build_query(user_name: str) -> Dict[str, str]:
    """Build common query parameters for ServiceNow table API calls."""
    return {
        "sysparm_query": f"assigned_to.user_name={user_name}^sys_updated_onONToday",
        "sysparm_fields": COMMON_FIELDS,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
        "sysparm_limit": "100",
    }


def _fetch_table(
    table_name: str,
    base_url: str,
    user_name: str,
    auth: HTTPBasicAuth,
) -> List[Ticket]:
    """Fetch tickets from a ServiceNow table and normalize records.

    Returns an empty list if the table has no matching records.
    Raises RuntimeError for request/HTTP/API parsing failures.
    """
    url = f"{base_url}/api/now/table/{table_name}"

    try:
        response = requests.get(
            url,
            params=_build_query(user_name),
            auth=auth,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f"Failed to query '{table_name}' from ServiceNow: {exc}") from exc

    try:
        payload = response.json()
        records = payload.get("result", [])
    except ValueError as exc:
        raise RuntimeError(
            f"Invalid JSON response from ServiceNow table '{table_name}'."
        ) from exc

    normalized: List[Ticket] = []
    for item in records:
        normalized.append(
            {
                "ticket_number": item.get("number", ""),
                "description": item.get("short_description", ""),
                "category": item.get("category", "Uncategorized") or "Uncategorized",
                "subcategory": item.get("subcategory", "") or "",
                "state": item.get("state", ""),
                "updated_at": item.get("sys_updated_on", ""),
            }
        )

    return normalized


def get_incidents(base_url: str, user_name: str, auth: HTTPBasicAuth) -> List[Ticket]:
    """Retrieve today's assigned incidents."""
    return _fetch_table("incident", base_url, user_name, auth)


def get_requests(base_url: str, user_name: str, auth: HTTPBasicAuth) -> List[Ticket]:
    """Retrieve today's assigned service request items."""
    return _fetch_table("sc_req_item", base_url, user_name, auth)


def group_by_category(tickets: List[Ticket]) -> GroupedTickets:
    """Group tickets first by category, then by subcategory."""
    grouped: GroupedTickets = defaultdict(lambda: defaultdict(list))
    for ticket in tickets:
        category = ticket.get("category") or "Uncategorized"
        subcategory = ticket.get("subcategory") or "No subcategory"
        grouped[category][subcategory].append(ticket)
    return grouped


def generate_report(grouped_tickets: GroupedTickets, report_date: dt.date) -> str:
    """Generate a human-readable daily report string."""
    lines: List[str] = []
    lines.append(f"Daily DPAC Ticket Report – {report_date.isoformat()}")
    lines.append("")

    total_tickets = 0
    category_counts: List[Tuple[str, int]] = []

    if not grouped_tickets:
        lines.append("No tickets updated today for the current user.")
        lines.append("")
    else:
        for category in sorted(grouped_tickets):
            lines.append(f"Category: {category}")
            lines.append("")
            category_total = 0

            for subcategory in sorted(grouped_tickets[category]):
                for ticket in grouped_tickets[category][subcategory]:
                    lines.append(f"- {ticket['ticket_number']}")
                    lines.append(f"  {ticket['description']}")
                    if ticket.get("subcategory"):
                        lines.append(f"  Subcategory: {ticket['subcategory']}")
                    lines.append("")
                    category_total += 1
                    total_tickets += 1

            category_counts.append((category, category_total))

    lines.append("Summary")
    lines.append("")

    if category_counts:
        for category, count in category_counts:
            lines.append(f"{category}: {count} ticket{'s' if count != 1 else ''}")
    else:
        lines.append("No categories to summarize.")

    lines.append("")
    lines.append(f"Total tickets handled: {total_tickets}")

    return "\n".join(lines).strip() + "\n"


def save_report(report_text: str, tickets: List[Ticket], report_date: dt.date) -> Tuple[str, str]:
    """Save TXT report and CSV export to disk and return output paths."""
    date_token = report_date.strftime("%Y%m%d")
    txt_path = f"daily_report_{date_token}.txt"
    csv_path = f"daily_report_{date_token}.csv"

    with open(txt_path, "w", encoding="utf-8") as txt_file:
        txt_file.write(report_text)

    csv_fields = [
        "ticket_number",
        "description",
        "category",
        "subcategory",
        "state",
        "updated_at",
    ]
    with open(csv_path, "w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(tickets)

    return txt_path, csv_path


def main() -> int:
    """Run the daily report process."""
    user_name = os.getenv("SERVICENOW_USER")
    password = os.getenv("SERVICENOW_PASS")

    if not user_name or not password:
        print(
            "Error: SERVICENOW_USER and SERVICENOW_PASS environment variables are required.",
            file=sys.stderr,
        )
        return 1

    auth = HTTPBasicAuth(user_name, password)

    try:
        incidents = get_incidents(SERVICENOW_BASE_URL, user_name, auth)
        requests_items = get_requests(SERVICENOW_BASE_URL, user_name, auth)
    except RuntimeError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1

    all_tickets = incidents + requests_items
    grouped = group_by_category(all_tickets)
    today = dt.date.today()

    report_text = generate_report(grouped, today)
    txt_path, csv_path = save_report(report_text, all_tickets, today)

    print(f"Report generated: {txt_path}")
    print(f"CSV exported: {csv_path}")
    print(f"Tickets processed: {len(all_tickets)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
