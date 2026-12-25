"""Cover images for the collections: a dimmed wall of posters with the name of the list over it. Drawn here with Pillow; only the posters come from the internet, and each is downloaded once."""
import hashlib, io, json, os, re, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
except ImportError:
    Image = None

VERSION = 1  # a higher number makes all covers again
W, H, GAP, COLUMNS, ROWS = 800, 1200, 14, 6, 7
TILE = (207, 310)
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "OpenSans.ttf")
FILM, SERIES = "#ffb84d", "#4dc4ff"
COLORS = {"Horror": "#ff5a4d", "Comedy": "#ffd84d", "Sci-Fi": "#4de1e8", "Family": "#7be07b", "Animation": "#ff9ed2", "Fantasy": "#b48cff", "Mystery": "#8f9bff", "Romance": "#ff7fa5", "Action": "#ff8a3d",
          "Adventure": "#5fd6a0", "Crime": "#e0595f", "Thriller": "#e0595f", "War": "#b9c07a", "Western": "#d9a066", "Documentary": "#9fd0c0",
          "rotten-tomatoes": "#fa5a3c", "metacritic": "#ffcc33", "sight-and-sound": "#5fd6a0", "afi": "#e3c878"}


class Unavailable(Exception):
    """The posters cannot be downloaded right now."""


def words(l):
    """What is written on the cover: a small line, the large text, and the coloured line under it."""
    kind = "SERIES" if l["kind"] == "series" else "FILMS"
    if m := re.fullmatch(r"(top)\s+(\d+)\b\s*(.*)", l["name"], re.I):
        return m[1].upper(), m[2], m[3].upper() or kind
    return "", l["name"].upper(), kind


def color(l):
    return COLORS.get(l["id"]) or COLORS.get(l.get("genre")) or (SERIES if l["kind"] == "series" else FILM)


def address(f):
    return f.get("poster") or "https://images.metahub.space/poster/medium/%s/img" % f["id"]


def signature(l):
    """Changes when the cover would look different."""
    return hashlib.sha256(json.dumps([VERSION, words(l), color(l), [address(f) for f in l["titles"][:COLUMNS * ROWS]]]).encode()).hexdigest()[:16]


def poster(folder, url):
    """The path of the saved small poster, or None when the title has none (remembered as an empty file)."""
    path = os.path.join(folder, hashlib.sha256(url.encode()).hexdigest()[:24] + ".jpg")
    if not os.path.exists(path):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (CatalogARR)"}), timeout=20) as o:
                b = o.read(10_000_000)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code not in (404, 410):
                raise Unavailable("code %d" % e.code)
            b = b""
        except OSError as e:
            raise Unavailable(type(e).__name__)
        out = io.BytesIO()
        try:
            Image.open(io.BytesIO(b)).convert("RGB").resize(TILE, Image.LANCZOS).save(out, "JPEG", quality=88)
        except (OSError, ValueError, Image.DecompressionBombError):
            out = io.BytesIO()
        with open(path + ".new", "wb") as f:
            f.write(out.getvalue())
        os.replace(path + ".new", path)
    return path if os.path.getsize(path) else None


def font(size, weight):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_axes([100, weight] if f.get_variation_axes()[0]["maximum"] == 100 else [weight, 100])
    return f


def width(text, f, space):
    return sum(f.getlength(z) for z in text) + space * (len(text) - 1) if space else f.getlength(text)


def fitting(text, size, weight, space, limit):
    """The largest font not above the size with which the text fits, and the letter spacing for it."""
    while size > 12:
        f, s = font(size, weight), size * space
        if width(text, f, s) <= limit:
            break
        size -= 2
    return f, s


def write(d, text, f, space, top, fill):
    """Centered text; top is where the capital letters begin."""
    x, y = (W - width(text, f, space)) / 2, top - f.getbbox("H")[1]
    if not space:
        return d.text((x, y), text, font=f, fill=fill)
    for z in text:
        d.text((x, y), z, font=f, fill=fill)
        x += f.getlength(z) + space


def capital(f):
    b = f.getbbox("H")
    return b[3] - b[1]


def split(text):
    """The large text in up to four lines, so that the longest line is as short as possible; small words do not stand alone."""
    w, best = text.split(), [text]
    for n in range(2, min(len(w), 4) + 1):
        def ways(rest, n):
            return [[" ".join(rest)]] if n == 1 else [[" ".join(rest[:i])] + z for i in range(1, len(rest) - n + 2) for z in ways(rest[i:], n - 1)]
        new = min(ways(w, n), key=lambda z: (max(map(len, z)), -min(map(len, z))))
        if max(map(len, new)) < max(map(len, best)) and min(map(len, new)) > 3:
            best = new
    return best


def draw(l, paths):
    """The finished cover as JPEG."""
    small, large, below = words(l)
    c = color(l)
    tiles = [Image.open(p) for p in paths]
    wall = Image.new("RGB", (COLUMNS * (TILE[0] + GAP), ROWS * (TILE[1] + GAP)), "#0c0c10")
    for i in range(COLUMNS * ROWS):  # a short list starts again, moved so the same posters are not in one column
        wall.paste(tiles[(i + i // len(tiles) * 2) % len(tiles)], (i % COLUMNS * (TILE[0] + GAP), i // COLUMNS * (TILE[1] + GAP)))
    wall = wall.rotate(12, Image.BICUBIC, expand=True)
    x, y = (wall.width - W) // 2, (wall.height - H) // 2
    im = wall.crop((x, y, x + W, y + H))
    im = Image.blend(im, Image.new("RGB", (W, H), c), .07)
    # darker in the middle, behind the text
    dark = Image.new("L", (W // 4, H // 4), 150)
    ImageDraw.Draw(dark).ellipse((W * -.02, H * .07, W * .27, H * .18), fill=70)
    ImageDraw.Draw(dark).ellipse((W * -.01, H * .08, W * .26, H * .17), fill=22)
    dark = dark.filter(ImageFilter.GaussianBlur(26)).resize((W, H), Image.BICUBIC)
    im = ImageChops.multiply(im, Image.merge("RGB", (dark,) * 3))
    d, room = ImageDraw.Draw(im), W - 110
    parts = []  # (text, font, spacing, colour, space above)
    if small:
        f, s = fitting(small, 118, 300, .3, room)
        parts.append((small, f, s, "white", 0))
        f, s = fitting(large, 350, 800, 0, room)
        parts.append((large, f, s, "white", 66))
    else:
        lines = split(large)
        f = min((fitting(z, 210, 800, 0, room)[0] for z in lines), key=lambda f: f.size)
        parts += [(z, f, 0, "white", f.size * .3 if n else 0) for n, z in enumerate(lines)]
    f, s = fitting(below, 76, 600, .17, room)
    parts += [(None, None, 0, c, 60), (below, f, s, c, 52)]
    y = (H - sum(a + (capital(f) if f else 8) for _, f, _, _, a in parts)) / 2
    for text, f, s, fill, above in parts:
        y += above
        if f:
            write(d, text, f, s, y, fill)
            y += capital(f)
        else:
            d.rounded_rectangle((W / 2 - 95, y, W / 2 + 95, y + 8), 4, fill=fill)
            y += 8
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def cover(folder, l):
    """The cover of the list, made again only when it would look different. None when there are no posters."""
    folder = os.path.join(folder, "covers")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "%s.%s.cover.jpg" % (l["id"], signature(l)))
    if not os.path.exists(path):
        with ThreadPoolExecutor(4) as x:
            paths = [p for p in x.map(lambda f: poster(folder, address(f)), l["titles"][:COLUMNS * ROWS]) if p]
        if not paths:
            return None
        b = draw(l, paths)
        with open(path + ".new", "wb") as f:
            f.write(b)
        os.replace(path + ".new", path)
    with open(path, "rb") as f:
        return f.read()


def clean(folder, lists):
    """Removes covers and posters that no list needs any more."""
    folder = os.path.join(folder, "covers")
    if os.path.isdir(folder):
        needed = {"%s.%s.cover.jpg" % (l["id"], signature(l)) for l in lists} | {hashlib.sha256(address(f).encode()).hexdigest()[:24] + ".jpg" for l in lists for f in l["titles"][:COLUMNS * ROWS]}
        for n in set(os.listdir(folder)) - needed:
            os.remove(os.path.join(folder, n))
