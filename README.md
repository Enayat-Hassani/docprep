# docprep

Prepare sensitive documents — passports, IDs, bank statements — for visa, immigration,
and portal uploads. Compress below a size cap, merge, split, convert phone photos,
unlock password-protected statements, and strip metadata.

**Built on one constraint: the tool never displays page content.** No page is rendered
into a terminal, a log, or an AI assistant's context. Everything it reports is
non-visual — page counts, dimensions, byte sizes.

Everything runs locally. Nothing is uploaded anywhere.

## Why

Visa portals cap uploads at 2–3 MB. The obvious fix — `gs -dPDFSETTINGS=/ebook` — quietly
fails on exactly the files people need it for. Two findings drove the design.

### 1. DPI downsampling silently does nothing on oversized pages

A 15 MB passport scan came back **byte-identical at every DPI**: 200, 150, 120, 100, 72.
Not "barely smaller" — the same size, every time.

The pages were **23″ × 33″**, roughly A0. The scanner had blown them up ~4.6× beyond
physical passport size. So `-dColorImageResolution=150` was really requesting ~700 dpi of
actual document, far above the source images. There was nothing to downsample, and
Ghostscript reported success while changing nothing.

DPI is the wrong knob whenever page geometry is untrustworthy. `docprep` measures the
page first, warns past 17″, then ignores DPI entirely: rasterize to explicit pixel
dimensions and binary-search JPEG quality for the largest setting that fits the budget.

### 2. Pillow's PDF writer silently re-encodes JPEG to Flate

The natural way to assemble the result is `Image.save(..., save_all=True)`. Its output
size is not predictable: it re-encodes JPEG streams to Flate rather than passing them
through, running **20× larger** in one configuration and **45% over a byte-accurate
estimate** in another. Any size search built on it silently overshoots and compensates by
discarding resolution you didn't need to lose. Re-opening an in-memory JPEG buffer does
*not* reliably fix it.

`docprep` writes the PDF container directly — ~40 lines, one `/DCTDecode` XObject per
page. Predicted size becomes exact, and it was worth **1.75× the pixels at identical
quality** on the reference file. It also means no `/Info` dictionary is ever created, so
output carries no metadata by construction.

## Install

```bash
git clone https://github.com/YOURNAME/docprep.git
cd docprep
brew install ghostscript qpdf exiftool
pip install pillow
```

As a Claude Code skill: copy `docprep.py` and `SKILL.md` into `~/.claude/skills/docprep/`.

## Usage

```bash
# full pipeline: merge everything, strip metadata, compress to the cap
python3 docprep.py prep photo1.jpg photo2.jpg statement.pdf --out submit.pdf --target-mb 3

python3 docprep.py compress big.pdf --target-mb 3 [--gray]
python3 docprep.py merge a.pdf b.pdf photo.jpg --out combined.pdf
python3 docprep.py split doc.pdf --pages 1-3,7 --out extract.pdf
python3 docprep.py images IMG_001.jpg IMG_002.jpg --out photos.pdf
python3 docprep.py unlock statement.pdf --password 900101012345
python3 docprep.py strip anything.pdf
```

`prep` is the one to reach for. Size limits apply *after* merging, which is where people
get stuck. Originals are never modified.

Budget is decimal MB — `--target-mb 3` means 3,000,000 bytes, not 3 MiB. Upload limits
are ambiguous and the conservative reading is the safe one.

## Privacy design

- **EXIF/GPS is stripped from photos automatically.** Phone pictures of documents embed
  the coordinates where they were taken — usually the applicant's home — and those
  otherwise travel to a government portal or a visa agent. `images` and `prep` re-encode
  from pixel data, so EXIF cannot survive.
- **PDF metadata is dropped on every write.** `Producer`, `CreateDate`, `Author`, `Title`
  and XMP leak scanning software and timestamps.
- **Stripping is a true rewrite,** via `qpdf --empty --pages`. Do not substitute
  `exiftool -all=` on a PDF: it appends an incremental update and the old values remain
  recoverable in the file bytes. Verified by grepping the raw output.
- **Page renders go to a RAM disk,** so plaintext document images never touch persistent
  storage. Falls back to a temp directory with a printed notice if unavailable.
- **Optional enforcement.** `examples/claude-code-hook/` contains a Claude Code PreToolUse
  hook that blocks reading document content and blocks `pdftotext`, `pdfimages`,
  `tesseract`, and similar. It is an accident guardrail, not a security boundary.

## Deliberately absent

**Redaction and OCR.** Blacking out an account number requires seeing the account number,
which contradicts the guarantee above. Use a dedicated viewer for that.

## Limits

Compression quality is bounded by the source. Noisy scans — watermarked visa pages,
grain — resist JPEG regardless of settings. On the reference 24-page passport, ~115 KB
per page was the floor; 3 MB across 24 such pages is genuinely tight, and the tool warns
when quality drops below 45 so you can check small print yourself.

Grayscale (`--gray`) buys less than expected on noisy scans — two quality points on the
reference file, because noise rather than colour is what resists compression. It helps on
genuinely black-and-white text.

RAM disk support is macOS-specific; other platforms fall back to temp files.

## Reference result

24-page passport scan, 23″×33″ pages: **14.93 MB → 2.79 MB** at 984×1400px, quality 31,
about 8 seconds. The same budget via Pillow's PDF writer only reached 744×1058px.

## License

MIT
