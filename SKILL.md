---
name: docprep
description: Prepare sensitive documents for visa, immigration, banking, or any portal upload - compress below a size cap, merge, split, convert phone photos to PDF, unlock password-protected statements, and strip metadata/EXIF-GPS. Never displays page content. Use for passports, IDs, scans, bank statements, certificates.
---

# docprep

Prepare identity and financial documents for upload. Page content is never rendered
into context.

```bash
D=~/.claude/skills/docprep/docprep.py

python3 $D prep photo1.jpg statement.pdf --out submit.pdf --target-mb 3   # full pipeline
python3 $D compress big.pdf --target-mb 3 [--gray]
python3 $D merge a.pdf b.pdf photo.jpg --out combined.pdf
python3 $D split doc.pdf --pages 1-3,7 --out extract.pdf
python3 $D images IMG_001.jpg IMG_002.jpg --out photos.pdf [--native]
python3 $D unlock statement.pdf --password 900101012345
python3 $D strip anything.pdf
```

`prep` is the one to reach for: merge everything in the order given, drop metadata,
then compress to the cap. Size limits apply *after* merging, which is where people
get stuck. Originals are never modified.

## Hard rule: never read the content

These are identity and financial documents. Do **not** use the Read tool on them or on
any rendered page, and do not run `pdftotext`, `pdfimages`, `pdftoppm`, `tesseract`, or
`strings` against them. Everything needed is non-visual: page counts, dimensions, byte
sizes. The tool prints exactly those.

A PreToolUse hook can enforce this per-project (see `examples/claude-code-hook/`);
elsewhere the rule is yours to follow. It is an
accident guardrail, not a security boundary — it covers the Read tool and common
extraction commands, but a determined process has other paths.

**Redaction and OCR are deliberately absent.** Blacking out an account number requires
seeing the account number, which contradicts the guarantee above. Do that in Preview.

## Privacy behaviour

- **EXIF/GPS is stripped from photos automatically.** Phone pictures of documents carry
  the coordinates of where they were taken — often the applicant's home — and those
  otherwise travel to a government portal or visa agent. `images` and `prep` re-encode
  from pixel data, so EXIF cannot survive.
- **PDF metadata is dropped on every write.** `Producer`, `CreateDate`, `Author`, `Title`
  and XMP leak scanning software and timestamps. `strip`/`merge`/`split` use
  `qpdf --empty --pages`, a true rewrite. Do **not** substitute `exiftool -all=` on a
  PDF: it appends an incremental update and the old values stay recoverable in the bytes.
- **Output has no `/Info` dictionary at all** — the PDF container is written by hand, so
  no metadata is ever created in the first place.
- **Page renders go to a RAM disk**, so plaintext document images never touch persistent
  storage. If it cannot be created the tool prints a NOTE and falls back to temp files.

## Read the geometry line before judging a compression result

**The trap:** if pages are physically oversized (say 23x33in instead of 8.5x11in), then
`gs -dColorImageResolution=150` yields a byte-identical file at every DPI. Nothing
downsamples, because a scan blown up ~4.6x means "150 dpi" on that canvas is really
~700 dpi of actual document — above the source images. The tool warns past 17in.

The fix, always applied: ignore DPI as a knob. Rasterize to explicit pixel dimensions,
then binary-search JPEG quality for the largest setting that fits. One render at a
ceiling resolution, whole search in memory. Per-page physical sizes are preserved, so
merged documents with mixed page sizes stay correct.

## Interpreting a poor result

Below quality ~45 the tool warns. Ask the user to verify small print themselves — for
passports, the MRZ (two machine-readable lines under the photo).

Dead ends, already measured, don't rediscover them:

- **Grayscale barely helps on noisy scans** — two quality points on the reference
  passport. Watermarked visa pages are high-frequency noise, and noise, not colour, is
  what resists JPEG. Still worth `--gray` for genuinely black-and-white text.
- **Alternate JPEG encoders** (Pillow optimize+progressive vs Ghostscript) came out even.
- **Pillow's PDF writer cannot be trusted for size.** It re-encodes JPEG to Flate rather
  than passing it through, unpredictably: 20x larger in one config, 45% over a
  byte-accurate estimate in another, so any size search built on it silently overshoots.
  Reopening an in-memory JPEG buffer does *not* reliably fix it. Hence the hand-written
  container — worth 1.75x the pixels at identical quality.

When it genuinely cannot fit, offer real options rather than degrading further: split
into halves (each gets the full budget), drop blank pages, or raise the target.

## Reference result

24-page passport scan, 23x33in pages: 14.93 MB -> 2.79 MB at 984x1400px quality 31, ~8s.
The same budget via Pillow's PDF writer only reached 744x1058px. ~115 KB/page is the
floor here; 3 MB across 24 noisy pages is genuinely tight.

Budget is decimal MB (`--target-mb 3` = 3,000,000 bytes), not MiB, since upload limits
are ambiguous and the conservative reading is the safe one.

## Requirements

`gs`, `qpdf`, `exiftool`, Pillow. macOS for the RAM disk (falls back gracefully elsewhere).
