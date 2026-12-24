import time
import random
import osmnx as ox
ox.settings.log_console = True
import matplotlib.pyplot as plt

bbox = (-8.005, 31.615, -7.975, 31.635)  # (ouest, sud, est, nord)

ox.settings.use_cache = True
ox.settings.requests_timeout = 90

MIRRORS = [
    "https://overpass-api.de/api",
    "https://overpass.private.coffee/api",
    "https://maps.vk.com/osm/tools/overpass/api",
]

def retry(fn, rounds=3, wait=15):
    for r in range(rounds):
        for url in MIRRORS:
            ox.settings.overpass_url = url
            try:
                print("Essai avec", url)
                return fn()
            except Exception as e:
                print("  echec :", str(e)[:90])
        time.sleep(wait)
        wait *= 2
    raise RuntimeError("Tous les serveurs Overpass sont indisponibles")

G = retry(lambda: ox.graph.graph_from_bbox(bbox, network_type='drive'))
edges = ox.graph_to_gdfs(G, nodes=False)

tags = {'natural': ['water', 'wood'], 'leisure': ['park', 'garden'],
        'landuse': ['forest', 'grass', 'recreation_ground']}
try:
    feats = retry(lambda: ox.features_from_bbox(bbox, tags=tags), rounds=1)
    feats = feats[feats.geom_type.isin(['Polygon', 'MultiPolygon'])]
except Exception:
    feats = None

W = {'motorway': 3.5, 'trunk': 3, 'primary': 2.5, 'secondary': 1.8, 'tertiary': 1.2}

def width(h):
    h = h[0] if isinstance(h, list) else h
    return W.get(h, 0.4)

def draw(fig_size, bg, road_color, palette, out, dpi):
    fig, ax = plt.subplots(figsize=fig_size, facecolor=bg)
    ax.set_facecolor(bg)
    if feats is not None:
        for geom in feats.geometry:
            c = random.choice(palette)
            polys = geom.geoms if hasattr(geom, 'geoms') else [geom]
            for p in polys:
                x, y = p.exterior.xy
                ax.fill(x, y, color=c, zorder=1)
    edges.plot(ax=ax, color=road_color,
               linewidth=[width(h) for h in edges['highway']], zorder=2)
    ax.set_xlim(bbox[0], bbox[2])
    ax.set_ylim(bbox[1], bbox[3])
    ax.set_aspect('equal')
    ax.axis('off')
    fig.savefig(out, dpi=dpi, bbox_inches='tight', pad_inches=0.2, facecolor=bg)
    plt.close(fig)

draw((8, 6.5), 'white', '#222222', ['#dddddd'], 'backgrounds/marrakech_map.jpg', 100)
draw((7.5, 10), '#f1e8d6', '#1a1a1a',
     ['#e6197b', '#28c4b8', '#f5b041', '#2ecc71'],
     'backgrounds/marrakech_map2.jpg', 100)
print("Termine : images creees dans backgrounds/")