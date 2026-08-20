# docprep

`docprep` is an AI-agent skill for preparing sensitive documents before you
upload or share them. It gives Claude Code, Codex, and other compatible agents a
local workflow for compressing, merging, splitting, converting, and sanitizing
PDFs and images without exposing document contents to the assistant.

The skill uses a bundled local command-line tool to perform the file operations.

It is useful for passports, IDs, bank statements, forms, and scanned records—
especially when a portal imposes file-size, format, or privacy requirements.

It can:

- compress a PDF below a byte limit
- merge PDFs and images
- split out selected pages
- convert phone photos to PDF
- remove PDF metadata and image EXIF/GPS data
- remove a PDF password when the password is known

The tool does not print or render page content. It reports only non-visual
information such as page counts, dimensions, and file sizes. The main use cases
include preparing documents for visa, immigration, banking, and similar portals.

## Why the compression method is explicit

Many upload portals accept files only up to 2–3 MB. Standard Ghostscript settings
use DPI as the main scaling control, but DPI can fail when a scan has incorrect page
geometry. For example, a page reported as 23 × 33 inches may not be downsampled as
expected, even when a lower DPI is requested.

`docprep` measures the page, rasterizes it to explicit pixel dimensions, and searches
for the highest JPEG quality that fits the requested byte limit. It writes the PDF
container directly with one JPEG image per page. This makes the size calculation
predictable and avoids an extra image re-encoding step by a PDF library.

The tool preserves each page's physical dimensions, including when a document has
pages of different sizes.

## Privacy behavior

- Processing is local. No files are uploaded by this tool.
- Images are re-encoded from pixel data, which removes EXIF/GPS data.
- PDFs written by `compress`, `merge`, `split`, and `prep` do not include an `/Info`
  dictionary. `strip` rewrites PDFs with qpdf instead of appending an incremental
  update.
- Compression renders temporary page images to a macOS RAM disk when possible. If a
  RAM disk cannot be created, the tool prints a notice and uses an on-disk temporary
  directory.
- The optional Claude Code hook blocks common content-reading and extraction tools.
  It is an accident guardrail, not a security boundary.

The tool does read document pixels in memory when it must convert or compress them.
It does not display those pixels or send them to an AI assistant.

Redaction and OCR are intentionally not included. Both require inspecting document
content; use a dedicated document viewer for those tasks.

## Install

```bash
cd docprep
brew install ghostscript qpdf exiftool
python3 -m pip install pillow
```

The RAM-disk path is macOS-specific. Other systems use a temporary directory.

To enable the repository's local pre-commit check, run this once after cloning:

```bash
git config core.hooksPath .githooks
```

The check refuses staged PDF and image files. `.gitignore` prevents ordinary accidental
adds; the hook also covers files added with `git add -f`.

### As an AI-agent skill

`SKILL.md` contains the instructions an AI coding agent needs when handling sensitive
documents with this tool. It is intended for Claude Code, Codex, and other agents that
support `SKILL.md`-style skills. Copy `docprep.py` and `SKILL.md` into the agent's
skill directory.

The files in `examples/claude-code-hook/` are optional and specific to Claude Code.
They block common accidental content reads; they are not a general security boundary.
To enable that example in a Claude Code project, copy the files as follows:

```bash
mkdir -p .claude/hooks
cp examples/claude-code-hook/no-content-read.sh .claude/hooks/
cp examples/claude-code-hook/settings.json .claude/settings.json
```

The example settings refer to the copied hook at
`.claude/hooks/no-content-read.sh`.

The Claude Code hook also requires `jq`.

## Usage

```bash
# Recommended: merge, remove metadata, and compress in one operation
python3 docprep.py prep photo1.jpg photo2.jpg statement.pdf \
  --out submit.pdf --target-mb 3

python3 docprep.py compress big.pdf --target-mb 3
python3 docprep.py merge a.pdf b.pdf photo.jpg --out combined.pdf
python3 docprep.py split doc.pdf --pages 1-3,7 --out extract.pdf
python3 docprep.py images IMG_001.jpg IMG_002.jpg --out photos.pdf
python3 docprep.py unlock statement.pdf --password 900101012345
python3 docprep.py strip anything.pdf
```

Original files are not modified. The output path is printed when the command
finishes.

`--target-mb` uses decimal megabytes: `--target-mb 3` means 3,000,000 bytes. This is
deliberately conservative because upload portals do not always describe their size
units clearly.

## Output quality and limits

Compression cannot create detail that is absent from the source. Noisy or heavily
watermarked scans may need a higher limit, grayscale output, or fewer pages. If the
search reaches JPEG quality below 45, the tool warns that small text should be
checked manually. For passports, check the machine-readable zone after compression.

If the file cannot fit the requested limit, try one of these options:

- use `--gray` for genuinely black-and-white documents
- split the document into smaller files
- remove blank pages
- increase the upload limit, if allowed

## Reference result

On a 24-page passport scan with 23 × 33 inch pages, `docprep` produced a 2.79 MB PDF
from a 14.93 MB source at 984 × 1400 pixels and JPEG quality 31. The run took about
8 seconds on the reference machine. At the same byte limit, Pillow's PDF writer
produced 744 × 1058 pixel pages because its JPEG handling made the output size less
predictable.

Results depend on the source files and machine.

## Requirements

- Python 3
- Pillow
- Ghostscript (`gs`)
- qpdf (`qpdf`)
- ExifTool (`exiftool`)
- `jq` (only for the optional Claude Code hook)

## License

MIT
