import re


def apply_custom_corrections(text, rules):
    ordered_rules = sorted(rules, key=lambda rule: len(rule["original"]), reverse=True)
    if not ordered_rules:
        return text, list(range(len(text))), []

    pattern = re.compile(
        "|".join(
            rf"(?<!\w){re.escape(rule['original'])}(?!\w)"
            for rule in ordered_rules
        ),
        re.IGNORECASE,
    )
    replacements = {rule["original"].casefold(): rule["corrected"] for rule in ordered_rules}
    output = []
    source_positions = []
    matched_rules = []
    cursor = 0
    transformed_cursor = 0

    for match in pattern.finditer(text):
        output.append(text[cursor:match.start()])
        source_positions.extend(range(cursor, match.start()))
        transformed_cursor += match.start() - cursor

        original = match.group(0)
        replacement = replacements[original.casefold()]
        if original.isupper():
            replacement = replacement.upper()
        elif original.istitle():
            replacement = replacement.title()

        output.append(replacement)
        source_positions.extend([match.start()] * len(replacement))
        transformed_start = transformed_cursor
        transformed_cursor += len(replacement)
        matched_rules.append({
            "original": original,
            "corrected": replacement,
            "start": match.start(),
            "end": match.end(),
            "transformed_start": transformed_start,
            "transformed_end": transformed_cursor,
        })
        cursor = match.end()

    output.append(text[cursor:])
    source_positions.extend(range(cursor, len(text)))
    return "".join(output), source_positions, matched_rules
