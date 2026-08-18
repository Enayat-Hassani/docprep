#!/usr/bin/env python3
"""docprep - prepare sensitive documents for upload without ever displaying content.

Subcommands: compress | merge | split | images | unlock | strip | prep

Nothing here renders page content into a terminal or an agent's context. Only byte
sizes, page counts, and pixel/point dimensions are ever printed. Intermediate page
renders are written to a RAM disk so plaintext document images never touch persistent
storage; if that is unavailable the tool says so and falls back to a temp directory.
"""
import argparse, contextlib, glob, io, os, shutil, subprocess, sys, tempfile
from PIL import Image

LONG_EDGES = [2200, 1900, 1600, 1400, 1200, 1100, 1000, 900, 800, 700, 600, 500]
Q_LO, Q_HI = 25, 88
A4_PT = (595.28, 841.89)
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".bmp", ".webp"}


# ---------------------------------------------------------------- secure temp

@contextlib.contextmanager
def secure_tmp(mb=1024):
    """RAM-disk scratch space so page renders never hit persistent storage."""
    label = f"DocPrepTmp{os.getpid()}"
    dev = path = None
    try:
        dev = subprocess.run(["hdiutil", "attach", "-nomount", f"ram://{mb * 2048}"],
                             capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["diskutil", "eraseVolume", "HFS+", label, dev],
                       capture_output=True, check=True)
        path = f"/Volumes/{label}"
    except Exception:
        if dev:
            subprocess.run(["hdiutil", "detach", dev], capture_output=True)
        dev = path = None

    if path:
        try:
            yield path
        finally:
            subprocess.run(["hdiutil", "detach", dev, "-force"], capture_output=True)
    else:
        print("NOTE: RAM disk unavailable; using on-disk temp (relies on FileVault).")
        d = tempfile.mkdtemp()
        try:
            yield d
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- pdf plumbing

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"failed: {' '.join(cmd[:3])}...\n{r.stderr.strip()[:400]}")
    return r


def is_encrypted(p):
    return subprocess.run(["qpdf", "--is-encrypted", p], capture_output=True).returncode == 0


def npages(p):
    try:
        return int(run(["qpdf", "--show-npages", p]).stdout.strip())
    except SystemExit:
        return 0


def mb(p):
    return os.path.getsize(p) / 1_048_576


def build_pdf(jpegs, dims, page_pts, gray=False):
    """Minimal PDF, one /DCTDecode image per page. Exact bytes, no /Info metadata.

    Pillow's PDF writer re-encodes JPEG to Flate unpredictably, which both bloats
    output and makes any size search overshoot. Writing the container directly
    avoids that and guarantees no metadata dictionary is ever created.
    """
    cs = b"/DeviceGray" if gray else b"/DeviceRGB"
    objs = [None, None]

    def add(body):
        objs.append(body)
        return len(objs)

    kids = []
    for data, (iw, ih), (W, H) in zip(jpegs, dims, page_pts):
        img = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s"
                  b" /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n"
                  % (iw, ih, cs, len(data)) + data + b"\nendstream")
        content = b"q %.2f 0 0 %.2f 0 0 cm /Im0 Do Q" % (W, H)
        cont = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f]"
                        b" /Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>"
                        % (W, H, img, cont)))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = (b"<< /Type /Pages /Count %d /Kids [%s] >>"
               % (len(kids), b" ".join(b"%d 0 R" % k for k in kids)))

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, start=1):
        offs.append(len(buf))
        buf += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(buf)
    buf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        buf += b"%010d 00000 n \n" % o
    buf += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, xref))
    return bytes(buf)


# ---------------------------------------------------------------- compress

def render_all(src, dpi, gray, tmp):
    run(["gs", f"-sDEVICE={'pnggray' if gray else 'png16m'}", f"-r{dpi:.4f}",
         "-dNOPAUSE", "-dQUIET", "-dBATCH", "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4",
         f"-sOutputFile={tmp}/p_%04d.png", src])
    return sorted(glob.glob(f"{tmp}/p_*.png"))


def probe_page1(src, tmp):
    run(["gs", "-sDEVICE=jpeg", "-r72", "-dJPEGQ=50", "-dNOPAUSE", "-dQUIET", "-dBATCH",
         "-dLastPage=1", f"-sOutputFile={tmp}/probe.jpg", src])
    with Image.open(f"{tmp}/probe.jpg") as im:
        w, h = im.size
    os.remove(f"{tmp}/probe.jpg")
    return w / 72.0, h / 72.0


def encode(base, long_edge, q, gray):
    out, dims = [], []
    for im in base:
        s = long_edge / max(im.size)
        w = im if s >= 1.0 else im.resize(
            (max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
        dims.append(w.size)
        buf = io.BytesIO()
        w.save(buf, "JPEG", quality=q, optimize=True, subsampling=0 if gray else 2)
        out.append(buf.getvalue())
        if w is not im:
            w.close()
    return out, dims


def compress(src, out, target_mb, gray, tmp):
    budget = int(target_mb * 1_000_000)  # decimal MB: conservative vs MiB caps
    win, hin = probe_page1(src, tmp)
    print(f"  pages={npages(src)}  page={win:.1f}x{hin:.1f}in  source={mb(src):.2f} MB"
          f"  target={target_mb} MB")
    if max(win, hin) > 17:
        print(f"  NOTE: oversized pages ({max(win,hin):.0f}in). Plain DPI downsampling "
              f"no-ops here; rasterizing instead.")

    rdpi = LONG_EDGES[0] / max(win, hin)
    paths = render_all(src, rdpi, gray, tmp)
    if not paths:
        sys.exit("no pages rendered")
    base = [Image.open(p).convert("L" if gray else "RGB") for p in paths]
    # per-page physical size, so mixed-size merged documents stay correct
    page_pts = [(im.width / rdpi * 72.0, im.height / rdpi * 72.0) for im in base]

    winner = None
    for le in LONG_EDGES:
        lo, hi, fit = Q_LO, Q_HI, None
        while lo <= hi:
            q = (lo + hi) // 2
            jp, dims = encode(base, le, q, gray)
            size = len(build_pdf(jp, dims, page_pts, gray))
            if size < budget:
                fit = (q, dims[0], size); lo = q + 1
            else:
                hi = q - 1
        if fit:
            q, d0, size = fit
            print(f"  fit at {d0[0]}x{d0[1]}px q={q} -> {size/1_048_576:.2f} MB")
            winner = (le, q); break
    if not winner:
        for im in base:
            im.close()
        sys.exit(f"cannot reach {target_mb} MB; try --gray, a higher target, or split")

    le, q = winner
    jp, dims = encode(base, le, q, gray)
    with open(out, "wb") as f:
        f.write(build_pdf(jp, dims, page_pts, gray))
    for im in base:
        im.close()
    if q < 45:
        print("  WARNING: quality below 45 - verify small print / MRZ legibility yourself.")
    return q


# ---------------------------------------------------------------- operations

def op_strip(src, out):
    """Rewrite without metadata. For PDFs this is a true rewrite, not an
    exiftool incremental update (which leaves old values recoverable)."""
    ext = os.path.splitext(src)[1].lower()
    if ext == ".pdf":
        run(["qpdf", "--empty", "--pages", src, "1-z", "--", out])
    else:
        if os.path.exists(out):
            os.remove(out)
        run(["exiftool", "-all=", "-o", out, src])
    return out


def op_merge(inputs, out, tmp):
    for p in inputs:
        if not os.path.exists(p):
            sys.exit(f"not found: {p}")
        if p.lower().endswith(".pdf") and is_encrypted(p):
            sys.exit(f"encrypted: {p}\n  run:  docprep unlock '{p}' --password ...")
    pdfs = []
    for p in inputs:
        if os.path.splitext(p)[1].lower() in IMG_EXT:
            conv = os.path.join(tmp, f"img{len(pdfs)}.pdf")
            op_images([p], conv)
            pdfs.append(conv)
        else:
            pdfs.append(p)
    cmd = ["qpdf", "--empty", "--pages"] + pdfs + ["--", out]  # also drops metadata
    run(cmd)
    return out


def op_images(imgs, out, fit=A4_PT):
    """Photos -> PDF. Re-encoding from pixel data drops all EXIF, including GPS."""
    jpegs, dims, pts = [], [], []
    for p in imgs:
        if not os.path.exists(p):
            sys.exit(f"not found: {p}")
        with Image.open(p) as im:
            im = im.convert("RGB")            # drops EXIF/GPS
            if fit:                       # scale to fit inside an A4 page box
                scale = min(fit[0] / im.width, fit[1] / im.height, 1.0)
            else:                         # native: treat source pixels as 150dpi
                scale = 72.0 / 150.0
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85, optimize=True, subsampling=2)
            jpegs.append(buf.getvalue()); dims.append(im.size)
            pts.append((im.width * scale, im.height * scale))
    with open(out, "wb") as f:
        f.write(build_pdf(jpegs, dims, pts))
    return out


def op_unlock(src, password, out):
    if not is_encrypted(src):
        print(f"  {src} is not encrypted; copying as-is")
        shutil.copy(src, out); return out
    r = subprocess.run(["qpdf", f"--password={password}", "--decrypt", src, out],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("wrong password, or the file uses an unsupported encryption scheme")
    return out


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(prog="docprep", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compress", help="shrink a PDF below a size cap")
    c.add_argument("src"); c.add_argument("--target-mb", type=float, default=3.0)
    c.add_argument("--gray", action="store_true"); c.add_argument("--out")

    m = sub.add_parser("merge", help="combine PDFs/images into one PDF (strips metadata)")
    m.add_argument("inputs", nargs="+"); m.add_argument("--out", required=True)

    s = sub.add_parser("split", help="extract page ranges, e.g. 1-3,7")
    s.add_argument("src"); s.add_argument("--pages", required=True); s.add_argument("--out", required=True)

    i = sub.add_parser("images", help="photos -> one PDF, EXIF/GPS removed")
    i.add_argument("imgs", nargs="+"); i.add_argument("--out", required=True)
    i.add_argument("--native", action="store_true", help="keep native size instead of fitting A4")

    u = sub.add_parser("unlock", help="remove password from a protected PDF")
    u.add_argument("src"); u.add_argument("--password", required=True); u.add_argument("--out")

    st = sub.add_parser("strip", help="remove metadata / EXIF")
    st.add_argument("src"); st.add_argument("--out")

    p = sub.add_parser("prep", help="images+PDFs -> merge -> strip -> compress to cap")
    p.add_argument("inputs", nargs="+"); p.add_argument("--out", required=True)
    p.add_argument("--target-mb", type=float, default=3.0); p.add_argument("--gray", action="store_true")

    a = ap.parse_args()
    dflt = lambda src, suf: os.path.splitext(src)[0] + suf + ".pdf"

    with secure_tmp() as tmp:
        if a.cmd == "compress":
            out = a.out or dflt(a.src, "_compressed")
            compress(a.src, out, a.target_mb, a.gray, tmp)
        elif a.cmd == "merge":
            out = a.out; op_merge(a.inputs, out, tmp)
            print(f"  merged {len(a.inputs)} file(s), metadata dropped")
        elif a.cmd == "split":
            out = a.out; run(["qpdf", "--empty", "--pages", a.src, a.pages, "--", out])
        elif a.cmd == "images":
            out = a.out; op_images(a.imgs, out, None if a.native else A4_PT)
            print(f"  {len(a.imgs)} image(s) -> PDF, EXIF/GPS removed")
        elif a.cmd == "unlock":
            out = a.out or dflt(a.src, "_unlocked"); op_unlock(a.src, a.password, out)
        elif a.cmd == "strip":
            out = a.out or (os.path.splitext(a.src)[0] + "_clean" + os.path.splitext(a.src)[1])
            op_strip(a.src, out)
        elif a.cmd == "prep":
            out = a.out
            merged = os.path.join(tmp, "merged.pdf")
            op_merge(a.inputs, merged, tmp)
            print(f"  merged {len(a.inputs)} file(s) -> {npages(merged)} pages, metadata dropped")
            compress(merged, out, a.target_mb, a.gray, tmp)

    print(f"\nWROTE {out}  {mb(out):.2f} MB  {npages(out)} pages")


if __name__ == "__main__":
    main()
