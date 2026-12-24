import io
import math
import os
import requests
from PIL import Image

URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
HEADERS = {"User-Agent": "EMSI-school-project/1.0"}


def _tile(lon, lat, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def build_satellite(w, s, e, n, path, z=15):
    if os.path.exists(path):
        return path
    x0, y1 = _tile(w, s, z)
    x1, y0 = _tile(e, n, z)
    tx0, tx1, ty0, ty1 = int(x0), int(x1), int(y0), int(y1)
    canvas = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
    total = (tx1 - tx0 + 1) * (ty1 - ty0 + 1)
    k = 0
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            r = requests.get(URL.format(z=z, x=tx, y=ty), headers=HEADERS, timeout=30)
            r.raise_for_status()
            tile = Image.open(io.BytesIO(r.content)).convert("RGB")
            canvas.paste(tile, ((tx - tx0) * 256, (ty - ty0) * 256))
            k += 1
            print(f"Satellite {k}/{total}")
    box = (int((x0 - tx0) * 256), int((y0 - ty0) * 256),
           int((x1 - tx0) * 256), int((y1 - ty0) * 256))
    canvas.crop(box).save(path, quality=92)
    return path

# Tuiles visibles uniquement, avec resolution adaptee et cache RAM borne.
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, time
from pathlib import Path
import json
from email.utils import parsedate_to_datetime


class SatelliteTiles:
    def __init__(self, bounds, base_zoom=13, max_zoom=19):
        self.bounds = bounds
        self.base_zoom = base_zoom
        self.max_zoom = max_zoom
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.pending = {}
        self.cache = OrderedDict()
        self.failed = {}
        self.revision = 0

    @staticmethod
    def fetch(key):
        z, x, y = key
        r = requests.get(URL.format(z=z, x=x, y=y), headers=HEADERS,
                         timeout=(4, 8))
        r.raise_for_status()
        with Image.open(io.BytesIO(r.content)) as im:
            if im.size != (256, 256):
                raise ValueError('Unexpected tile size')
            return im.convert('RGB')

    def collect(self):
        for key, future in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[key]
            try:
                self.cache[key] = future.result()
                self.cache.move_to_end(key)
                while len(self.cache) > 256:
                    self.cache.popitem(last=False)
                self.revision += 1
            except Exception:
                self.failed[key] = monotonic() + 30
        for key, until in list(self.failed.items()):
            if until <= monotonic():
                del self.failed[key]

    def choose_zoom(self, value):
        return math.ceil(value)

    def layout(self, camera, size):
        w, s, e, n = self.bounds
        cx, cy, zoom = camera
        W, H = size
        left, top = _tile(w, n, 0)
        right, bottom = _tile(e, s, 0)
        # Camera world coordinates are in base-screen pixels.
        span = (right-left, bottom-top)
        x0 = left + cx / W * span[0]
        y0 = top + cy / H * span[1]
        x1 = x0 + span[0] / zoom
        y1 = y0 + span[1] / zoom
        ideal = self.choose_zoom(math.log2(max(W/(256*(x1-x0)), H/(256*(y1-y0)))))
        z = max(0, min(self.max_zoom, max(self.base_zoom, ideal)))
        # Eviter une grille gigantesque si la zone est tres large ou si
        # un niveau minimal trop eleve est demande.
        while True:
            factor = 2**z
            ax,ay,bx,by = (v*factor for v in (x0,y0,x1,y1))
            columns = max(0,min(factor,math.ceil(bx))-max(0,math.floor(ax)))
            rows = max(0,min(factor,math.ceil(by))-max(0,math.floor(ay)))
            if columns*rows <= 160 or z == 0:
                break
            z -= 1
        keys = [(z,x,y) for x in range(max(0,math.floor(ax)),min(factor,math.ceil(bx)))
                for y in range(max(0,math.floor(ay)),min(factor,math.ceil(by)))]
        return (ax,ay,bx,by), keys

    def prepare(self, keys):
        # Cancel queued requests for tiles which are no longer on screen.
        wanted = set(keys)
        for key, future in list(self.pending.items()):
            if key not in wanted and future.cancel():
                del self.pending[key]
        for key in keys:
            if len(self.pending) >= 12:
                break
            if key not in self.cache and key not in self.pending and key not in self.failed:
                self.pending[key] = self.pool.submit(self.fetch, key)

    def tile_image(self, key):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        # A lower-resolution parent is used while the precise tile loads.
        z,x,y = key
        for d in range(1,min(z,8)+1):
            parent = (z-d,x>>d,y>>d)
            if parent in self.cache:
                im = self.cache[parent]
                self.cache.move_to_end(parent)
                scale = 2**d
                a,b = (x%scale)*256/scale,(y%scale)*256/scale
                return im.transform((256,256),Image.Transform.EXTENT,
                    (a,b,a+256/scale,b+256/scale),Image.Resampling.BILINEAR)
        return None

    def pause(self):
        self.collect()
        for key, future in list(self.pending.items()):
            if future.cancel():
                del self.pending[key]

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


OSM_URL = os.environ.get("SMARTPATH_OSM_TILES", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
OSM_HEADERS = {"User-Agent": "EMSI-SmartPath-Student-Visualizer/1.0"}


def cache_expiry(headers, now):
    directives = {part.strip().split('=',1)[0].lower(): part.strip().split('=',1)[-1].strip('"')
                  for part in headers.get('Cache-Control','').split(',') if part.strip()}
    if 'no-cache' in directives or 'no-store' in directives:
        return now
    if 'max-age' in directives:
        try:
            return now + max(0, int(directives['max-age']) - int(headers.get('Age',0)))
        except ValueError:
            pass
    if headers.get('Expires'):
        try:
            return parsedate_to_datetime(headers['Expires']).timestamp()
        except (ValueError, TypeError, OverflowError):
            pass
    return now + 7 * 86400


class OpenStreetMapTiles(SatelliteTiles):
    """Only the current viewport; separate persistent HTTP cache for OSM."""
    def __init__(self, bounds, cache_dir='cache/osm_standard'):
        super().__init__(bounds, base_zoom=0, max_zoom=19)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.last_view = None
        self.stable_since = 0
        self.blocked_until = 0

    def choose_zoom(self, value):
        return round(value)

    def prepare(self, keys):
        wanted = tuple(keys)
        if wanted != self.last_view:
            self.last_view = wanted
            self.stable_since = monotonic()
            self.pause()
        if monotonic() - self.stable_since < 0.25 or monotonic() < self.blocked_until:
            return
        # At most two outstanding requests, never prefetch other levels.
        for key in keys:
            if len(self.pending) >= 2:
                break
            if key not in self.cache and key not in self.pending and key not in self.failed:
                self.pending[key] = self.pool.submit(self.fetch, key)

    def collect(self):
        for key, future in list(self.pending.items()):
            if future.done() and not future.cancelled():
                error = future.exception()
                if isinstance(error, requests.HTTPError) and error.response is not None and error.response.status_code in (403,429):
                    try:
                        delay = max(300, int(error.response.headers.get('Retry-After', '300')))
                    except ValueError:
                        delay = 300
                    self.blocked_until = max(self.blocked_until, monotonic()+delay)
        super().collect()

    def fetch(self, key):
        z,x,y = key
        folder = self.cache_dir / str(z) / str(x)
        image_path = folder / (str(y)+'.png')
        meta_path = folder / (str(y)+'.json')
        meta = {}
        cached = None
        try:
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            with Image.open(image_path) as im:
                if im.size == (256,256): cached = im.convert('RGB')
        except (OSError, ValueError, TypeError):
            pass
        if cached is not None and meta.get('expires',0) > time():
            return cached
        headers = dict(OSM_HEADERS)
        if cached is not None:
            if meta.get('etag'): headers['If-None-Match'] = meta['etag']
            if meta.get('modified'): headers['If-Modified-Since'] = meta['modified']
        response = requests.get(OSM_URL.format(z=z,x=x,y=y), headers=headers, timeout=(4,8))
        if response.status_code == 304 and cached is not None:
            image = cached
        else:
            response.raise_for_status()
            with Image.open(io.BytesIO(response.content)) as im:
                if im.size != (256,256): raise ValueError('Unexpected OSM tile size')
                image = im.convert('RGB')
        if 'no-store' not in response.headers.get('Cache-Control','').lower():
            folder.mkdir(parents=True, exist_ok=True)
            if response.status_code != 304:
                temp = image_path.with_suffix('.tmp')
                image.save(temp, format='PNG')
                os.replace(temp,image_path)
            meta = {'expires': cache_expiry(response.headers,time()),
                    'etag': response.headers.get('ETag', meta.get('etag')),
                    'modified': response.headers.get('Last-Modified', meta.get('modified'))}
            temp = meta_path.with_suffix('.tmp')
            temp.write_text(json.dumps(meta),encoding='utf-8')
            os.replace(temp,meta_path)
        else:
            image_path.unlink(missing_ok=True)
            meta_path.unlink(missing_ok=True)
        return image
