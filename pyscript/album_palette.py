import colorsys

@pyscript_executor
def _cover_url(content_id):
    import json
    from urllib.parse import quote
    from urllib.request import Request, urlopen
    req = Request("https://open.spotify.com/oembed?url=" + quote(content_id, safe=""),
                  headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(urlopen(req, timeout=10).read()).get("thumbnail_url")

@pyscript_executor
def _itunes_cover(title, artist):
    """Cover art (600 px) of the matching track from the iTunes Search API, or None."""
    import json, re
    from urllib.parse import quote_plus
    from urllib.request import Request, urlopen

    def norm(text):
        text = re.sub(r"[\(\[].*?[\)\]]", "", (text or "").lower())
        return re.sub(r"[^a-z0-9]+", "", text)

    url = ("https://itunes.apple.com/search?term=%s&media=music&entity=song&limit=10"
           % quote_plus("%s %s" % (artist, title)))
    data = json.loads(urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=10).read())
    t, a = norm(title), norm(artist)
    for item in data.get("results", []):
        art = item.get("artworkUrl100")
        if not art:
            continue
        it, ia = norm(item.get("trackName")), norm(item.get("artistName"))
        same_title = it == t or (min(len(it), len(t)) >= 4 and (it.startswith(t) or t.startswith(it)))
        same_artist = (not a) or a in ia or ia in a
        if same_title and same_artist:
            return art.replace("100x100bb", "600x600bb")
    return None

@pyscript_executor
def _compute(url, n):
    """Return up to n [hue, saturation, brightness] colors that are really in the cover,
    ordered by how much of the artwork they cover (weighted towards colorful ones)."""
    from io import BytesIO
    from urllib.request import Request, urlopen
    from PIL import Image
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    img = Image.open(BytesIO(urlopen(req, timeout=10).read())).convert("RGB")
    img.thumbnail((64, 64))
    total = img.width * img.height
    q = img.quantize(colors=12, method=Image.MEDIANCUT)
    pal = q.getpalette()
    cols = []
    for count, idx in q.getcolors():
        r, g, b = pal[idx * 3: idx * 3 + 3]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        cols.append((count / total, h, s, v))

    def hue_gap(a, b):
        d = abs(a - b)
        return min(d, 1 - d)

    chromatic = [c for c in cols if c[0] >= 0.02 and c[2] >= 0.2 and c[3] >= 0.2]
    chromatic.sort(key=lambda c: c[0] * (0.35 + c[2]), reverse=True)
    out = []
    for share, h, s, v in chromatic:
        if any(hue_gap(h, o[0]) < 0.05 for o in out):
            continue
        out.append((h, s, v))
        if len(out) == n:
            break
    if not out:  # black / white / grey artwork: use what is actually there
        cols.sort(reverse=True)
        out = [(h, s, v) for _, h, s, v in cols[:1]]
    return [[round(h * 360) % 360,
             round(min(1.0, s * 1.1) * 100),
             round(min(100, max(35, v * 110)))] for h, s, v in out]

@service(supports_response="only")
async def album_palette(entity_id="media_player.living_room_tv", count=5):
    attrs = state.getattr(entity_id)
    url = None
    cid = attrs.get("media_content_id") or ""
    if cid.startswith("spotify:track:"):
        try:
            url = _cover_url(cid)
        except Exception as e:
            log.warning("album_palette: oembed failed: %s", e)
    if not url:
        title = (attrs.get("media_title") or "").strip()
        artist = (attrs.get("media_artist") or "").split("\u2022")[0].split(",")[0].strip()
        if title:
            try:
                url = _itunes_cover(title, artist)
            except Exception as e:
                log.warning("album_palette: itunes cover failed: %s", type(e).__name__)
    if not url and attrs.get("entity_picture"):
        url = "http://localhost:8123" + attrs["entity_picture"]
    if not url:
        log.warning("album_palette: no artwork source for %s", entity_id)
        return {"palette": []}
    palette = _compute(url, int(count))
    log.info("album_palette: %s -> %s", url, palette)
    return {"palette": palette}

@pyscript_executor
def _bpm_lookup(api_key, title, artist):
    import json, re
    from urllib.parse import quote_plus
    from urllib.request import Request, urlopen
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", title).strip()
    lookup = quote_plus("song:%s artist:%s" % (title, artist))
    url = "https://api.getsong.co/search/?api_key=%s&type=both&lookup=%s" % (api_key, lookup)
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = json.loads(urlopen(req, timeout=10).read())
    results = data.get("search")
    if isinstance(results, list):
        for item in results:
            try:
                bpm = int(item.get("tempo"))
            except (TypeError, ValueError):
                continue
            if 40 <= bpm <= 250:
                return bpm
    return 0

@pyscript_executor
def _preview_bpm(title, artist):
    """Estimate tempo from the 30 s iTunes preview clip of the track."""
    import json, os, re, shutil, subprocess, tempfile
    from urllib.parse import quote_plus
    from urllib.request import Request, urlopen
    import numpy as np

    ua = {"User-Agent": "Mozilla/5.0"}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return 0

    def norm(text):
        text = re.sub(r"[\(\[].*?[\)\]]", "", (text or "").lower())
        return re.sub(r"[^a-z0-9]+", "", text)

    url = ("https://itunes.apple.com/search?term=%s&media=music&entity=song&limit=10"
           % quote_plus("%s %s" % (artist, title)))
    data = json.loads(urlopen(Request(url, headers=ua), timeout=10).read())
    t, a = norm(title), norm(artist)
    preview = None
    for item in data.get("results", []):
        if not item.get("previewUrl"):
            continue
        it, ia = norm(item.get("trackName")), norm(item.get("artistName"))
        same_title = it == t or (min(len(it), len(t)) >= 4 and (it.startswith(t) or t.startswith(it)))
        same_artist = (not a) or a in ia or ia in a
        if same_title and same_artist:
            preview = item["previewUrl"]
            break
    if not preview:
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "preview.m4a")
        with open(src, "wb") as fh:
            fh.write(urlopen(Request(preview, headers=ua), timeout=20).read())
        raw = subprocess.run(
            [ffmpeg, "-v", "error", "-i", src, "-t", "30", "-ac", "1", "-ar", "11025",
             "-f", "s16le", "pipe:1"],
            capture_output=True, timeout=40, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    sr, frame, hop = 11025, 512, 128
    if x.size < sr * 5:
        return 0
    win = np.hanning(frame).astype(np.float32)
    n_frames = 1 + (x.size - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n_frames)[:, None]
    mag = np.log1p(10.0 * np.abs(np.fft.rfft(x[idx] * win, axis=1)))
    flux = np.maximum(mag[1:] - mag[:-1], 0.0).sum(axis=1)
    k = int(0.5 * sr / hop)
    env = np.maximum(flux - np.convolve(flux, np.ones(k) / k, mode="same"), 0.0)
    if env.max() <= 0:
        return 0
    env = env / env.max()
    fps = sr / hop
    n = env.size
    spec = np.fft.rfft(env - env.mean(), n=2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    ac = ac / (ac[0] + 1e-9)
    bpms = np.arange(70.0, 180.25, 0.25)
    scores = np.zeros(bpms.size)
    for i, b in enumerate(bpms):
        lag = fps * 60.0 / b
        total = 0.0
        for mult, w in ((1, 1.0), (2, 0.5), (4, 0.25)):
            pos = lag * mult
            j = int(pos)
            if j + 1 >= n:
                continue
            frac = pos - j
            total += w * ((1 - frac) * ac[j] + frac * ac[j + 1])
        scores[i] = total * np.exp(-0.5 * (np.log2(b / 120.0) / 0.9) ** 2)
    best = int(np.argmax(scores))
    return int(round(float(bpms[best]))) if scores[best] > 0 else 0

@service(supports_response="only")
async def track_bpm(entity_id="media_player.living_room_tv"):
    attrs = state.getattr(entity_id)
    key = state.get("input_text.getsongbpm_api_key")
    title = (attrs.get("media_title") or "").strip()
    artist = (attrs.get("media_artist") or "").split("\u2022")[0].split(",")[0].strip()
    if not title:
        return {"bpm": 0, "source": "none"}
    bpm = 0
    source = "none"
    if key and key not in ("unknown", "unavailable"):
        try:
            bpm = _bpm_lookup(key, title, artist)
        except Exception as e:
            log.warning("track_bpm: getsongbpm failed: %s", type(e).__name__)
            bpm = 0
        if bpm:
            source = "getsongbpm"
    if not bpm:
        try:
            bpm = _preview_bpm(title, artist)
        except Exception as e:
            log.warning("track_bpm: preview analysis failed: %s", type(e).__name__)
            bpm = 0
        if bpm:
            source = "audio-preview"
    log.info("track_bpm: %s - %s -> %s (%s)", artist, title, bpm, source)
    return {"bpm": bpm, "source": source}
