"""Compare review transcriptions with the dictionary used by the resolved OCR config."""

import argparse
import csv
import hashlib
import io
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path


def inspect_texts(records, characters, max_text_length):
    checks = Counter()
    missing_characters = Counter()
    examples = []
    for crop_id, text in records:
        checks["rows"] += 1
        missing = Counter(character for character in text if character not in characters)
        missing_characters.update(missing)
        issue = [name for name, failed in (
            ("empty", not text.strip()),
            ("line_or_tab", any(character in text for character in "\r\n\t")),
            ("missing_dictionary_character", bool(missing)),
            ("too_long", len(text) > max_text_length),
        ) if failed]
        if issue:
            checks["flagged_rows"] += 1
            checks.update(issue)
            if len(examples) < 20:
                examples.append({"crop_id": crop_id, "issues": issue})
    return {
        "rows": checks["rows"],
        "flagged_rows": checks["flagged_rows"],
        "issues_by_type": {key: count for key, count in sorted(checks.items())
                           if key not in {"rows", "flagged_rows"}},
        "missing_characters": {f"U+{ord(char):04X}": {"name": unicodedata.name(char, "unknown"), "count": count}
                               for char, count in sorted(missing_characters.items())},
        "examples": examples,
    }


def audit(review_csv, dictionary, use_space_char, max_text_length):
    if max_text_length <= 0:
        raise ValueError("max_text_length must be positive")
    dictionary_bytes = dictionary.read_bytes()
    entries = [line.rstrip("\r") for line in dictionary_bytes.decode("utf-8").split("\n")]
    characters = {line for line in entries if len(line) == 1}
    if not characters:
        raise ValueError("dictionary contains no single-character labels")
    if use_space_char:
        characters.add(" ")

    review_bytes = review_csv.read_bytes()
    reader = csv.DictReader(io.StringIO(review_bytes.decode("utf-8-sig"), newline=""), strict=True)
    fields = {"crop_id", "source_transcription", "confirmed_transcription", "review_status"}
    if not fields <= set(reader.fieldnames or ()):
        raise ValueError("missing review CSV columns")
    seen = set()
    approved, source = [], []
    for row in reader:
        crop_id = row["crop_id"]
        if None in row or None in row.values() or not crop_id.strip() or crop_id in seen:
            raise ValueError(f"malformed or duplicate crop: {crop_id!r}")
        seen.add(crop_id)
        if row["review_status"] == "accepted":
            approved.append((crop_id, row["confirmed_transcription"]))
        if row["source_transcription"]:
            source.append((crop_id, row["source_transcription"]))
    return {
        "dictionary_sha256": hashlib.sha256(dictionary_bytes).hexdigest(),
        "review_sha256": hashlib.sha256(review_bytes).hexdigest(),
        "use_space_char": use_space_char,
        "max_text_length": max_text_length,
        "single_character_labels": len(characters),
        "review_rows": len(seen),
        "accepted": inspect_texts(approved, characters, max_text_length),
        "source_only": inspect_texts(source, characters, max_text_length),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-csv", type=Path, required=True)
    parser.add_argument("--dictionary", type=Path, required=True)
    parser.add_argument("--use-space-char", action=argparse.BooleanOptionalAction, required=True)
    parser.add_argument("--max-text-length", type=int, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.review_csv, args.dictionary, args.use_space_char, args.max_text_length)
        result = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(result)
        else:
            sys.stdout.write(result)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(2, f"OCR dictionary audit failed: {exc}\n")
    accepted = report["accepted"]
    return int(not accepted["rows"] or bool(accepted["flagged_rows"]))


if __name__ == "__main__":
    sys.exit(main())
