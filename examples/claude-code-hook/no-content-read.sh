#!/bin/bash
# Blocks any path that would surface PDF/image CONTENT to the agent.
# Scope: this project only (wired in .claude/settings.json).
# This is an accident guardrail, NOT a security boundary — see SKILL.md.

INPUT=$(cat)
TOOL=$(echo "$INPUT" | jq -r '.tool_name // ""')
CMD=$(echo "$INPUT" | jq -r '.tool_input.command // ""')
FILE=$(echo "$INPUT" | jq -r '.tool_input.file_path // ""')

MEDIA_RE='\.(pdf|png|jpe?g|gif|webp|heic|heif|tiff?|bmp|avif|svg)$'

# Self-modification guard
if [[ "$CMD" =~ no-content-read\.sh || "$FILE" =~ no-content-read\.sh ]]; then
  echo '{"decision":"ask","message":"⚠️  Agent is modifying the PDF content-read guardrail."}'
  exit 0
fi

# 1. Read tool pointed at a media file — this renders images into context.
if [[ "$TOOL" == "Read" ]] && echo "$FILE" | grep -qiE "$MEDIA_RE"; then
  echo '{"decision":"deny","message":"🚫 BLOCKED: reading PDF/image content is not allowed in this project. Use ~/.claude/skills/docprep/docprep.py — it never displays page content. Page counts, dimensions and sizes come from its output."}'
  exit 2
fi

# 2. Bash content-extraction tools.
if [[ "$TOOL" == "Bash" ]]; then
  EXTRACT='pdftotext|pdfimages|pdftoppm|pdftocairo|tesseract|ocrmypdf|mutool[[:space:]]+(draw|extract)|qpdf[[:space:]]+--show-object|strings[[:space:]]+.*\.pdf|exiftool[[:space:]]+.*-b'
  if echo "$CMD" | grep -qiE "$EXTRACT"; then
    echo '{"decision":"deny","message":"🚫 BLOCKED: that command extracts PDF text/images. Use docprep.py, which reports only sizes and dimensions."}'
    exit 2
  fi
  # Dumping a media file to stdout puts its bytes in context.
  if echo "$CMD" | grep -qiE '^[[:space:]]*(cat|head|tail|xxd|hexdump|od|base64)[[:space:]]' \
     && echo "$CMD" | grep -qiE "$MEDIA_RE|\.(pdf|png|jpe?g)[\"'[:space:]]"; then
    echo '{"decision":"deny","message":"🚫 BLOCKED: dumping media file bytes. Use docprep.py."}'
    exit 2
  fi
fi

exit 0
