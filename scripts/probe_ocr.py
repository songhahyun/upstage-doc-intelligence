"""M0 probe: Upstage Document OCR (docs/api-notes.md §3).

Usage: python scripts/probe_ocr.py IMAGE [IMAGE ...]
Prints page size, billed pages and the first words, to compare coordinates with IE.
"""

from __future__ import annotations

import sys

import httpx

from _probe_common import TIMEOUT, sample_paths, save_fixture, settings


def main() -> None:
    key, base = settings()
    url = f"{base}/v1/document-digitization"
    for sample in sample_paths(sys.argv[1:]):
        with sample.open("rb") as fh:
            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {key}"},
                data={"model": "ocr"},
                files={"document": (sample.name, fh)},
                timeout=TIMEOUT,
            )
        out = save_fixture("ocr", sample, resp)
        print(f"{sample.name}: HTTP {resp.status_code} -> {out}")
        if not resp.is_success:
            print("  error:", resp.text[:500])
            continue
        data = resp.json()
        print("  numBilledPages:", data.get("numBilledPages"))
        print("  metadata.pages:", data.get("metadata", {}).get("pages"))
        for page in data.get("pages", []):
            words = page.get("words", [])
            size = f"{page.get('width')}x{page.get('height')}"
            print(f"  page {page.get('id')}: {size}, {len(words)} words")
            for word in words[:5]:
                box = word.get("boundingBox", {}).get("vertices")
                print("   ", repr(word.get("text")), word.get("confidence"), box)


if __name__ == "__main__":
    main()
