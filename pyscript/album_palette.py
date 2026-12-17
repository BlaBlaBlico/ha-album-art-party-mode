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
def _compute(url, n):
    from io import BytesIO
    from urllib.request import Request, urlopen
    from PIL import Image
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    img = Image.open(BytesIO(urlopen(req, timeout=10).read())).convert("RGB")
    img.thumbnail((100, 100))
    q = img.quantize(colors=16, method=Image.MEDIANCUT)
    pal = q.getpalette()
    cols = []
    for count, idx in sorted(q.getcolors(), reverse=True):
        r, g, b = pal[idx * 3: idx * 3 + 3]
        cols.append((count, *colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)))
    out = []
    for min_s, min_v in ((0.35, 0.35), (0.2, 0.25), (0.08, 0.15)):
        for count, h, s, v in cols:
            if s < min_s or v < min_v:
                continue
            if any(min(abs(h - o), 1 - abs(h - o)) < 0.06 for o, _ in out):
                continue
            out.append((h, s))
            if len(out) == n:
                break
        if len(out) == n:
            break
    return [[round(h * 360), round(max(s, 0.6) * 100)] for h, s in out]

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

@service(supports_response="only")
async def track_bpm(entity_id="media_player.living_room_tv"):
    attrs = state.getattr(entity_id)
    key = state.get("input_text.getsongbpm_api_key")
    title = (attrs.get("media_title") or "").strip()
    artist = (attrs.get("media_artist") or "").split(",")[0].strip()
    if not key or key in ("unknown", "unavailable") or not title:
        return {"bpm": 0}
    try:
        bpm = _bpm_lookup(key, title, artist)
    except Exception as e:
        log.warning("track_bpm: lookup failed: %s", type(e).__name__)
        bpm = 0
    log.info("track_bpm: %s - %s -> %s", artist, title, bpm)
    return {"bpm": bpm}
