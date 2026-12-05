#!/usr/bin/env python3
import json
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation


TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
WINDOW_SECONDS = 5 * 60
AMOUNT_TOLERANCE = Decimal("0.01")


def prepare_events(events):
    prepared = []
    for index, event in enumerate(events):
        parsed = event.get("parsed") or {}
        timestamp = event["ts"]
        prepared.append({
            "index": index,
            "source": event.get("source"),
            "ts": timestamp,
            "datetime": datetime.strptime(timestamp, TIME_FORMAT),
            "amount": parsed.get("amount"),
            "direction": parsed.get("direction"),
            "merchant": parsed.get("merchant"),
            "tail": parsed.get("tail"),
            "kind": parsed.get("kind"),
        })
    return sorted(prepared, key=lambda event: (event["datetime"], event["index"]))


def same_transaction(left, right):
    if left["direction"] != right["direction"] or left["kind"] != right["kind"]:
        return False
    if abs((left["datetime"] - right["datetime"]).total_seconds()) > WINDOW_SECONDS:
        return False
    try:
        amount_difference = abs(Decimal(str(left["amount"])) - Decimal(str(right["amount"])))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return amount_difference <= AMOUNT_TOLERANCE


def merge_events(events):
    groups = []
    for event in prepare_events(events):
        matches = [
            group for group in groups
            if all(same_transaction(event, member) for member in group["members"])
        ]
        if matches:
            group = min(
                matches,
                key=lambda candidate: min(
                    abs((event["datetime"] - member["datetime"]).total_seconds())
                    for member in candidate["members"]
                ),
            )
            group["members"].append(event)
            if group["merchant"] is None and event["merchant"] is not None:
                group["merchant"] = event["merchant"]
            if group["tail"] is None and event["tail"] is not None:
                group["tail"] = event["tail"]
            if event["source"] not in group["sources"]:
                group["sources"].append(event["source"])
        else:
            groups.append({
                "members": [event],
                "amount": event["amount"],
                "direction": event["direction"],
                "merchant": event["merchant"],
                "tail": event["tail"],
                "kind": event["kind"],
                "sources": [event["source"]],
                "ts": event["ts"],
                "datetime": event["datetime"],
            })

    groups.sort(key=lambda group: group["datetime"])
    return [
        {
            "amount": group["amount"],
            "direction": group["direction"],
            "merchant": group["merchant"],
            "tail": group["tail"],
            "kind": group["kind"],
            "sources": group["sources"],
            "ts": group["ts"],
        }
        for group in groups
    ]


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as input_file:
        events = json.load(input_file)
    print(json.dumps(merge_events(events), ensure_ascii=False))


if __name__ == "__main__":
    main()
