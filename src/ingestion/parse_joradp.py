import json
import re
from pathlib import Path
import pymupdf as fitz


MONTHS_FR = {
    "janvier": "01",
    "février": "02",
    "fevrier": "02",
    "mars": "03",
    "avril": "04",
    "mai": "05",
    "juin": "06",
    "juillet": "07",
    "août": "08",
    "aout": "08",
    "septembre": "09",
    "octobre": "10",
    "novembre": "11",
    "décembre": "12",
    "decembre": "12",
}

ISSUE_DATE_RE = re.compile(
    r"(?:Correspondant au|du)\s+(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(\d{4})",
    re.IGNORECASE,
)

MINISTRY_RE = re.compile(
    r"\b(MINISTERE\s+(?:DE\s+L['’]|DU\s+|DES\s+|DE\s+)[A-ZÉÈÊÀÂÔÛÇ\s,'’-]{4,80})",
)

ARTICLE_SPLIT_RE = re.compile(
    r"(?im)^(?=(?:Article|Art\.?|المادة)\s+(?:\d+|1er|premier|الأولى|الثانية|الثالثة)\b)"
)

ARTICLE_REF_RE = re.compile(
    r"^((?:Article|Art\.?|المادة)\s+(?:\d+|1er|premier|الأولى|الثانية|الثالثة))\b",
    re.IGNORECASE,
)


def parse_french_date(text: str) -> str | None:
    match = ISSUE_DATE_RE.search(text)
    if not match:
        return None
    day, month_str, year = match.groups()
    month = MONTHS_FR.get(month_str.lower())
    if not month:
        return None
    return f"{year}-{month}-{int(day):02d}"


def detect_section(text: str, page_num: int) -> str:
    upper = text.upper()
    if "SOMMAIRE" in upper and page_num <= 5:
        return "sommaire"
    if "DECISIONS INDIVIDUELLES" in upper:
        return "decisions_individuelles"
    if "ARRETES" in upper or "MINISTERE " in upper:
        return "arretes_et_avis"
    if "DECRETS" in upper or "DECRET " in upper:
        return "decrets"
    return "general"


def clean_text(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_chunk(text: str, max_chars: int = 1400, overlap: int = 200) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        chunks.append(text[start : start + max_chars].strip())
        start += max_chars - overlap
    return [c for c in chunks if c]


def parse_joradp_folder(raw_dir: Path, out_file: Path) -> list[dict]:
    records: list[dict] = []
    pdf_files = sorted(raw_dir.glob("*.pdf"))

    for pdf_path in pdf_files:
        doc_id = pdf_path.stem
        issue_date: str | None = None
        current_section = "general"
        current_ministry: str | None = None
        chunk_idx = 0

        with fitz.open(pdf_path) as doc:
            for page_num, page in enumerate(doc, start=1):
                raw = page.get_text("text").strip()
                if not raw:
                    continue

                if issue_date is None and page_num <= 4:
                    issue_date = parse_french_date(raw)

                detected_sec = detect_section(raw, page_num)
                if detected_sec != "general":
                    current_section = detected_sec

                min_match = MINISTRY_RE.search(raw)
                if min_match:
                    current_ministry = re.sub(r"\s+", " ", min_match.group(1)).strip().title()

                tagged_page = f"[Page {page_num}]\n{raw}"
                parts = [p.strip() for p in ARTICLE_SPLIT_RE.split(tagged_page) if p.strip()]

                for part in parts:
                    art_match = ARTICLE_REF_RE.match(part.strip())
                    article_ref = (
                        re.sub(r"\s+", " ", art_match.group(1)).strip()
                        if art_match
                        else None
                    )
                    cleaned = clean_text(part)
                    if len(cleaned) < 40:
                        continue

                    for piece in split_chunk(cleaned):
                        records.append(
                            {
                                "doc_id": doc_id,
                                "source_file": pdf_path.name,
                                "chunk_index": chunk_idx,
                                "issue_date": issue_date,
                                "section": current_section,
                                "ministry": current_ministry,
                                "article_ref": article_ref,
                                "content": piece,
                            }
                        )
                        chunk_idx += 1

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Parsed {len(pdf_files)} JORADP PDFs -> {len(records)} chunks saved to {out_file}")
    return records


if __name__ == "__main__":
    parse_joradp_folder(
        Path("data/raw/joradp"),
        Path("data/processed/joradp_chunks.json"),
    )