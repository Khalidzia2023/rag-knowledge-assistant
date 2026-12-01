"""Human-readable page and row locations."""


def format_location(item):
    kind = item["location_type"]
    if item["start"] == item["end"]:
        return f"{kind} {item['start']}"
    return f"{kind}s {item['start']}-{item['end']}"


def citation_label(hit):
    return f"{hit['source']}, {format_location(hit)}"
