import pygame
import osmnx as ox
import networkx as nx
import numpy as np
import os
import argparse
import hashlib
from functools import lru_cache
from PIL import Image
from shapely.geometry import Polygon, LineString, MultiLineString
from geopy.distance import distance as geopy_distance, geodesic
from visualization import trace_greedy_bfs, trace_dijkstra, trace_a_star, trace_bellman_ford, trace_bfs, trace_dfs, draw_complexity_info, shortest_edge, edge_cost
import math
from time import perf_counter
from threading import Thread
from queue import SimpleQueue, Empty
from complexity import algorithm_complexities

# Configuration de la localisation (modifiable dans PyCharm).
LOCATION = "Targa, Marrakech, Maroc"
RADIUS_KM = 20.0  # distance depuis le centre dans chaque direction
USE_SAT = True
SAT_ZOOM = 13  # niveau minimal des tuiles; detail adapte a la camera

parser = argparse.ArgumentParser(description="Pathfinding Visualizer")
parser.add_argument("--place", default=LOCATION)
parser.add_argument("--radius-km", type=float, default=RADIUS_KM)
parser.add_argument("--sat-zoom", type=int, default=SAT_ZOOM)
parser.add_argument("--no-satellite", action="store_true")
args = parser.parse_args()
LOCATION, RADIUS_KM, SAT_ZOOM = args.place, args.radius_km, args.sat_zoom
USE_SAT = USE_SAT and not args.no_satellite
if not math.isfinite(RADIUS_KM) or RADIUS_KM <= 0:
    parser.error("Le rayon doit etre un nombre positif.")
if not 0 <= SAT_ZOOM <= 19:
    parser.error("Le zoom satellite doit etre entre 0 et 19.")

# -----------------------------------------------------------------------------
# Initialize Pygame
pygame.init()
HAND_CURSOR = pygame.SYSTEM_CURSOR_HAND
ARROW_CURSOR = pygame.SYSTEM_CURSOR_ARROW

pygame.display.set_caption(f"Pathfinding Algorithms - {LOCATION}")

info = pygame.display.Info()
screen_width, screen_height = info.current_w, info.current_h
display = pygame.display.set_mode((screen_width, screen_height))   # vraie fenetre
screen = pygame.Surface((screen_width, screen_height))             # surface "monde"
display.fill((0, 0, 0))
# -----------------------------------------------------------------------------


# Defining colors
ALT_HEADING_TEXT_COLOR = (87, 9, 135)
HEADING_TEXT_COLOR = (67, 56, 120)
ALT_BUTTON_BG_COLOR = (87, 9, 135, 128)
BUTTON_BG_COLOR = (67, 56, 120, 128 + 64)
ROAD_COLOR = (50, 50, 50)
NODE_COLOR = (244, 208, 240)
START_COLOR = (255, 0, 0)
END_COLOR = (0, 255, 0)
TRACE_COLOR = (64, 224, 208)
FINAL_PATH_COLOR = (255, 0, 0)
LABEL_COLOR = (50, 50, 50)
BUILDING_COLOR = (235, 235, 235)
BACKGROUND_COLOR = (255, 255, 255)
POND_COLOR = (173, 216, 230)
PARK_COLOR = (144, 238, 144)
WOOD_COLOR = (144, 238, 144)
WETLAND_COLOR = (175, 238, 238)
GRASS_COLOR = (173, 255, 47)
FOREST_COLOR = (85, 107, 47)
TREE_COLOR = (144, 238, 144)
BEACH_COLOR = (255, 228, 196)
CLIFF_COLOR = (210, 180, 140)
FARMLAND_COLOR = (255, 248, 220)
ORCHARD_COLOR = (255, 228, 181)


def safe_font(path, size):
    try:
        return pygame.font.Font(path, size)
    except Exception:
        return pygame.font.SysFont(None, size)

calgary_font = safe_font(os.path.join("fonts", "Calgary_DEMO.ttf"), 28)
vingue_rg_font = safe_font(os.path.join("fonts", "vinque rg.otf"), 64)


def safe_image_load(path, convert_alpha=True):
    try:
        img = pygame.image.load(path)
        return img.convert_alpha() if convert_alpha else img.convert()
    except Exception:
        s = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.rect(s, (200, 200, 200), s.get_rect(), border_radius=4)
        return s


ribbon_label_image = pygame.transform.scale(safe_image_load(os.path.join("images", "ribbon_chip.png")), (int(screen_width/1.3), 40))
ribbon_label_image_short = pygame.transform.scale(safe_image_load(os.path.join("images", "ribbon_chip.png")), (int(screen_width/3), 40))
start_marker_image = safe_image_load(os.path.join("images", "red_marker_32.png"))
end_marker_image = safe_image_load(os.path.join("images", "green_marker_32.png"))
fixed_marker_image = safe_image_load(os.path.join("images", "pin_32.png"))
bmsit_logo_image = safe_image_load(os.path.join("images", "bmsit_64.png"))
home_image = safe_image_load(os.path.join("images", "home_32.png"))
rail_factory_image = safe_image_load(os.path.join("images", "rail_factory_32.png"))
car_image = safe_image_load(os.path.join("images", "car_top.png"))
scooty_image = safe_image_load(os.path.join("images", "scooty_top.png"))
directions = [i * 22.5 for i in range(16)]
car_images = {angle: pygame.transform.rotate(car_image, -angle + 90) for angle in directions}
scooty_images = {angle: pygame.transform.rotate(scooty_image, -angle + 270) for angle in directions}
vehicle_images = car_images
vehicle_image = car_image


COLORS = {
    'dijkstra': (255, 69, 0),
    'greedy_bfs': (205, 130, 50),
    'a_star': (50, 205, 50),
    'bellman_ford': (0, 191, 255),
    'bfs': (255, 215, 0),
    'dfs': (138, 43, 226)
}


# Hierarchie visuelle : plus le rang est grand, plus la route est locale.
ROAD_RANK = {'motorway': 0, 'trunk': 0, 'primary': 1, 'secondary': 2,
             'tertiary': 3, 'residential': 4, 'unclassified': 4,
             'living_street': 4, 'service': 5, 'pedestrian': 5}
SHOW_ROADS = True
SHOW_LABELS = True


def render_text_scaled(font_name_or_obj, text, size, color):
    if isinstance(font_name_or_obj, pygame.font.Font):
        base_font = font_name_or_obj
    else:
        base_font = pygame.font.SysFont(font_name_or_obj, max(10, int(size * 3)))
    try:
        text_surface = base_font.render(text, True, color)
        scaled_surface = pygame.transform.smoothscale(text_surface, (max(1, text_surface.get_width() // 3), max(1, text_surface.get_height() // 3)))
        return scaled_surface
    except Exception:
        fallback_font = pygame.font.SysFont(None, size)
        return fallback_font.render(text, True, color)


# Centre GPS : latitude, longitude. Targa est fourni comme exemple fixe
# pour eviter une ambiguite de geocodage du nom de quartier.
ox.settings.use_cache = True
if LOCATION.strip().casefold() == "targa, marrakech, maroc":
    center = (31.6495833, -8.0546361)
else:
    center = ox.geocode(LOCATION)

# OSMnx 2.x : (ouest, sud, est, nord), distance en metres.
bbox = ox.utils_geo.bbox_from_point(center, dist=RADIUS_KM * 1000)
west, south, east, north = bbox
if not (-180 <= west < east <= 180 and -85.05112878 <= south < north <= 85.05112878):
    raise ValueError("Zone hors limites Web Mercator ou traversant l'antimeridien.")
print(f"Chargement de {LOCATION} : {RADIUS_KM:g} km autour du centre {center}", flush=True)
G = ox.graph.graph_from_bbox(bbox, network_type='drive')
print(f"Graphe : {len(G)} sommets, {G.number_of_edges()} arcs", flush=True)


vehicle_path = []
current_vehicle_pos_index = 0
vehicle_path_updated = False


tags = {
    'natural': ['water', 'wood', 'wetland', 'tree', 'beach', 'cliff'],
    'landuse': ['residential', 'commercial', 'industrial', 'forest', 'meadow', 'grass', 'farmland', 'orchard', 'vineyard', 'park']
}
# Ne pas telecharger des polygones inutilises en mode satellite.
geometries = []

# Emprise Web Mercator : meme echelle sur les deux axes, sans etirer la carte.
minx, miny, maxx, maxy = west, south, east, north
mercator = lambda lat: math.asinh(math.tan(math.radians(lat)))
inverse_mercator = lambda y: math.degrees(math.atan(math.sinh(y)))
left, right = math.radians(minx), math.radians(maxx)
top, bottom = mercator(maxy), mercator(miny)
ratio = screen_width / screen_height
if (right-left)/(top-bottom) < ratio:
    extra = ((top-bottom)*ratio-(right-left))/2
    left, right = max(-math.pi,left-extra), min(math.pi,right+extra)
else:
    extra = ((right-left)/ratio-(top-bottom))/2
    top, bottom = min(math.pi,top+extra), max(-math.pi,bottom-extra)
minx,maxx = math.degrees(left),math.degrees(right)
miny,maxy = inverse_mercator(bottom),inverse_mercator(top)


def normalize(val, min_val, max_val, new_min, new_max):
    if min_val == miny and max_val == maxy:
        r = (top-mercator(val))/(top-bottom)
    else:
        r = (val-min_val)/(max_val-min_val)
    return new_min+r*(new_max-new_min)


def project(x,y):
    return ((math.radians(x)-left)/(right-left)*screen_width,
            (top-mercator(y))/(top-bottom)*screen_height)


pos = {node: project(data['x'],data['y']) for node,data in G.nodes(data=True)}
start = list(G.nodes())[0]
end = list(G.nodes())[-1]
node_ids = list(pos)
node_xy = np.array([pos[n] for n in node_ids])

# Garder les routes sous forme vectorielle. Une seule projection par geometrie.
road_vectors = []
road_label_candidates = []
for u,v,key,data in G.edges(keys=True,data=True):
    highway = data.get('highway','unclassified')
    names = highway if isinstance(highway,list) else [highway]
    rank = min((ROAD_RANK.get(str(name).replace('_link',''),4) for name in names), default=4)
    raw_name = data.get("name")
    road_name = next((n for n in (raw_name if isinstance(raw_name,list) else [raw_name]) if isinstance(n,str) and n.strip()), None)
    geometry = data.get('geometry')
    lines = list(geometry.geoms) if isinstance(geometry,MultiLineString) else [geometry]
    for line in lines:
        pts = [project(x,y) for x,y,*_ in line.coords] if isinstance(line,LineString) and not line.is_empty else [pos[u],pos[v]]
        if len(pts)<2: continue
        xs,ys = zip(*pts)
        road_vectors.append((rank,pts,(min(xs),min(ys),max(xs),max(ys))))
        if road_name and rank <= 4:
            length = sum(math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(pts,pts[1:]))
            if length > 0:
                road_label_candidates.append((rank, -length, road_name, pts, (min(xs),min(ys),max(xs),max(ys))))
road_vectors.sort(key=lambda item:-item[0])
road_bounds = np.array([item[2] for item in road_vectors], dtype=float).reshape(-1,4)
road_ranks = np.array([item[0] for item in road_vectors])

# Les polygones restent disponibles en mode carte dessinee.
polygon_vectors = []
for _, geom in geometries.iterrows() if hasattr(geometries,'iterrows') else []:
    shape = geom.geometry
    if not isinstance(shape,Polygon) or shape.is_empty: continue
    tag = geom.get('natural','')
    land = geom.get('landuse','')
    color = {'water':POND_COLOR,'wood':WOOD_COLOR,'wetland':WETLAND_COLOR}.get(str(tag))
    color = color or {'forest':FOREST_COLOR,'grass':GRASS_COLOR,'park':PARK_COLOR,'residential':BUILDING_COLOR,'commercial':BUILDING_COLOR,'farmland':FARMLAND_COLOR}.get(str(land))
    if color: polygon_vectors.append((color,[project(x,y) for x,y,*_ in shape.exterior.coords]))

from satellite import SatelliteTiles, OpenStreetMapTiles
bounds = (minx,miny,maxx,maxy)
satellite_tiles = SatelliteTiles(bounds,base_zoom=SAT_ZOOM)
osm_tiles = OpenStreetMapTiles(bounds)
road_label_candidates.sort(key=lambda item: (item[0], item[1]))
place_queue = SimpleQueue()
place_labels = []
place_revision = 0
place_loading_started = False


def load_place_labels():
    # One optional request for named places, not one request per zoom.
    try:
        features = ox.features_from_bbox(bbox, tags={
            'place': ['city','town','village','suburb','quarter','neighbourhood','hamlet'],
            'amenity': ['hospital','university','college'],
            'tourism': ['museum','attraction'],
        })
        found = []
        ranks = {'city':0,'town':1,'suburb':2,'village':2,'quarter':3,'hamlet':3,'neighbourhood':4}
        for _, row in features.iterrows():
            name = row.get('name:fr')
            if not isinstance(name,str) or not name.strip(): name = row.get('name')
            shape = row.geometry
            if not isinstance(name,str) or not name.strip() or shape is None or shape.is_empty: continue
            point = shape.representative_point()
            rank = ranks.get(str(row.get('place')),5)
            found.append((rank,name,project(point.x,point.y)))
        place_queue.put(sorted(found,key=lambda item:item[0]))
    except Exception as error:
        print(f'Noms de lieux indisponibles : {error}',flush=True)
        place_queue.put([])


# Le menu reste identique; la carte de fond est actualisee pendant le menu.
map_surface = pygame.Surface((screen_width, screen_height))
map_surface.fill((45,52,56) if USE_SAT else BACKGROUND_COLOR)
menu_screen_bg_image = map_surface.copy()
render_key = None
road_render_key = None
road_layer = pygame.Surface((screen_width,screen_height),pygame.SRCALPHA)
map_font = pygame.font.SysFont(None, 20)
label_fonts = {size: pygame.font.SysFont('arial',size,bold=(size>=19)) for size in (14,16,19,23)}
label_layer = pygame.Surface((screen_width,screen_height),pygame.SRCALPHA)
label_render_key = None



class SquareButton:
    def __init__(self, x, y, height, text, font_size, text_color, hover_text_color, background_color, border_color, border_width):
        self.rect = pygame.Rect(int(x), int(y), int(height * 8), int(height))
        self.text = text
        self.font_size = font_size
        self.text_color = text_color
        self.hover_text_color = hover_text_color
        self.background_color = background_color
        self.border_color = border_color
        self.border_width = border_width
        self.hover_font_size = int(font_size * 1.2)
        self.is_hovered = False
        self.font = pygame.font.get_default_font()
        self.hover_font = pygame.font.get_default_font()

    def draw(self, screen):
        s = pygame.Surface((self.rect.width, self.rect.height), pygame.SRCALPHA)
        pygame.draw.rect(s, self.background_color, s.get_rect(), border_radius=12)
        screen.blit(s, self.rect.topleft)
        pygame.draw.rect(screen, self.border_color, self.rect, self.border_width, border_radius=12)

        if self.is_hovered:
            text_surface = render_text_scaled(self.hover_font, self.text, self.hover_font_size, self.hover_text_color)
        else:
            text_surface = render_text_scaled(self.font, self.text, self.font_size, self.text_color)
        text_rect = text_surface.get_rect(center=self.rect.center)
        screen.blit(text_surface, text_rect)

    def update(self, mouse_pos):
        self.is_hovered = self.rect.collidepoint(mouse_pos)

    def check_click(self, mouse_pos, mouse_pressed):
        if self.rect.collidepoint(mouse_pos) and mouse_pressed:
            change_algorithm(self.text)


class ButtonLayout:
    def __init__(self, x, y, button_size, margin, rows, cols, button_texts, font_size, text_color, hover_text_color, background_color, border_color, border_width):
        self.buttons = []
        for row in range(rows):
            for col in range(cols):
                button_x = x + (button_size + margin) * col
                button_y = y + (button_size + margin) * row
                text_index = row * cols + col
                text = button_texts[text_index] if text_index < len(button_texts) else ''
                button = SquareButton(button_x, button_y, button_size, text, font_size, text_color, hover_text_color, background_color, border_color, border_width)
                self.buttons.append(button)

    def draw(self, screen):
        for button in self.buttons:
            button.draw(screen)

    def update(self, mouse_pos):
        for button in self.buttons:
            button.update(mouse_pos)

    def check_click(self, mouse_pos, mouse_pressed):
        for button in self.buttons:
            button.check_click(mouse_pos, mouse_pressed)


button_texts = ["Dijkstra's", "GBFS (Greedy BFS)", "A* (A-Star)", "BFS (Breadth First Search)", "DFS (Depth First Search)", "Bellman-Ford"]
button_layout = ButtonLayout(screen_width / 7, screen_width / 5, 50, 20, 6, 1, button_texts, 24, (255, 255, 255), (228, 177, 240, 255), BUTTON_BG_COLOR, ROAD_COLOR, 4)


def load_gif(gif_filename, target_size):
    frames = []
    try:
        with Image.open(gif_filename) as img:
            for frame in range(0, getattr(img, "n_frames", 1)):
                img.seek(frame)
                frame_img = img.convert("RGBA").copy().resize(target_size, Image.LANCZOS)
                mode = frame_img.mode
                size = frame_img.size
                data = frame_img.tobytes()
                frame_surface = pygame.image.fromstring(data, size, mode)
                frames.append(frame_surface)
    except Exception:
        s = pygame.Surface(target_size, pygame.SRCALPHA)
        pygame.draw.rect(s, (200, 200, 200), s.get_rect())
        frames = [s]
    return frames


def menu_screen():
    global running, last_update, frame_index

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

    mouse_pos = pygame.mouse.get_pos()
    mouse_pressed = pygame.mouse.get_pressed()[0]

    screen.blit(menu_screen_bg_image, (0, 0))
    screen.blit(ribbon_label_image, (screen_width / 2 - ribbon_label_image.get_size()[0] / 2, 95))

    heading = vingue_rg_font.render(LOCATION.split(",")[0], True, HEADING_TEXT_COLOR)
    heading_rect = heading.get_rect()
    heading_rect.center = (screen_width / 2, 50)
    screen.blit(heading, heading_rect)

    sub_heading = calgary_font.render("Visualizing Map-Finding Algorithms - A Comparison", True, LABEL_COLOR)
    sub_heading_rect = sub_heading.get_rect()
    sub_heading_rect.center = (screen_width / 2, 100 + 35 / 2)
    screen.blit(sub_heading, sub_heading_rect)

    button_layout.update(mouse_pos)
    button_layout.check_click(mouse_pos, mouse_pressed)
    button_layout.draw(screen)

    any_hover = any(button.is_hovered for button in button_layout.buttons)
    try:
        if any_hover:
            pygame.mouse.set_cursor(pygame.cursors.Cursor(HAND_CURSOR))
        else:
            pygame.mouse.set_cursor(pygame.cursors.Cursor(ARROW_CURSOR))
    except Exception:
        pass

    current_time = pygame.time.get_ticks()
    if current_time - last_update > frame_duration:
        frame_index = (frame_index + 1) % num_frames
        last_update = current_time

    if num_frames > 0:
        screen.blit(frames[frame_index], (int(screen_width / 1.7), int(screen_height / 3)))


def world_to_screen(point):
    return (round((point[0]-cam_x)*zoom), round((point[1]-cam_y)*zoom))


@lru_cache(maxsize=1024)
def label_image(name,size):
    font = label_fonts[size]
    # Small dark halo for legibility on both light and dark imagery.
    text = font.render(name,True,(255,255,248))
    outline = font.render(name,True,(29,34,37))
    image = pygame.Surface((text.get_width()+4,text.get_height()+4),pygame.SRCALPHA)
    for dx,dy in ((0,2),(4,2),(2,0),(2,4),(1,1),(3,1),(1,3),(3,3)):
        image.blit(outline,(dx,dy))
    image.blit(text,(2,2))
    return image


def render_labels(camera):
    global label_render_key
    key = (camera,place_revision)
    if key == label_render_key: return
    label_layer.fill((0,0,0,0))
    occupied = []
    used = set()
    frame = pygame.Rect(8,8,screen_width-16,screen_height-16)
    # Approximate geographic scale; prevents street labels at city-wide zoom.
    km_visible = 2 * RADIUS_KM / zoom
    def put(name,point,size,kind):
        if len(occupied)>=100 or (kind,name) in used: return False
        image = label_image(name,size)
        rect = image.get_rect(center=point)
        padding = rect.inflate(18,10)
        if not frame.contains(rect) or any(padding.colliderect(other) for other in occupied): return False
        label_layer.blit(image,rect)
        occupied.append(padding)
        used.add((kind,name))
        return True
    for rank,name,point in place_labels:
        limit = 100 if rank<=1 else 45 if rank==2 else 20 if rank==3 else 10 if rank==4 else 4
        if km_visible <= limit:
            put(name,world_to_screen(point),23 if rank<=1 else 19 if rank<=3 else 16,'place')
    if km_visible <= 20:
        max_rank = 2 if km_visible>8 else 3 if km_visible>4 else 4
        vx,vy = cam_x+screen_width/zoom,cam_y+screen_height/zoom
        for rank,neg_length,name,pts,box in road_label_candidates:
            if rank>max_rank: break
            if len(occupied)>=100: break
            if ('road',name) in used or -neg_length*zoom<35: continue
            if box[2]<cam_x or box[0]>vx or box[3]<cam_y or box[1]>vy: continue
            # Label the middle of a visible segment, not the off-screen midpoint of the road.
            candidates = []
            for a,b in zip(pts,pts[1:]):
                a,b = world_to_screen(a),world_to_screen(b)
                middle = ((a[0]+b[0])//2,(a[1]+b[1])//2)
                if frame.collidepoint(middle): candidates.append((math.hypot(b[0]-a[0],b[1]-a[1]),middle))
            for _,middle in sorted(candidates,reverse=True)[:3]:
                if put(name,middle,14,'road'): break
    label_render_key = key


def render_map():
    global render_key, road_render_key, place_labels, place_revision, place_loading_started
    camera = (cam_x,cam_y,zoom)
    size = (screen_width,screen_height)
    active = satellite_tiles if USE_SAT else osm_tiles
    inactive = osm_tiles if USE_SAT else satellite_tiles
    inactive.pause()
    active.collect()
    extent,keys = active.layout(camera,size)
    active.prepare(keys)
    if USE_SAT and SHOW_LABELS and not place_loading_started:
        place_loading_started = True
        Thread(target=load_place_labels,daemon=True).start()
    try:
        place_labels = place_queue.get_nowait()
        place_revision += 1
    except Empty:
        pass
    key = (camera,USE_SAT,SHOW_ROADS,SHOW_LABELS,active.revision,place_revision)
    if key == render_key: return
    map_surface.fill((38,45,48) if USE_SAT else (239,241,243))
    x0,y0,x1,y1 = extent
    drawn = 0
    for tile_key in keys:
        z,x,y = tile_key
        im = active.tile_image(tile_key)
        if im is None: continue
        px0,px1 = round((x-x0)/(x1-x0)*screen_width),round((x+1-x0)/(x1-x0)*screen_width)
        py0,py1 = round((y-y0)/(y1-y0)*screen_height),round((y+1-y0)/(y1-y0)*screen_height)
        if px1<=px0 or py1<=py0: continue
        tile = pygame.image.fromstring(im.tobytes(),im.size,'RGB')
        tile = pygame.transform.smoothscale(tile,(px1-px0,py1-py0))
        map_surface.blit(tile,(px0,py0))
        drawn += 1
    if USE_SAT:
        map_surface.fill((215,215,215),special_flags=pygame.BLEND_RGB_MULT)
    # OSM already includes styled roads; use local vectors only as fallback.
    if (USE_SAT and SHOW_ROADS) or (not USE_SAT and drawn==0):
        rkey = (camera,USE_SAT)
        if rkey != road_render_key:
            road_layer.fill((0,0,0,0))
            # Detail progressif : en vue large, masquer les petites rues.
            detail = 2 if zoom < 1.7 else 3 if zoom < 2.8 else 4 if zoom < 5 else 5
            if RADIUS_KM <= 5: detail = max(detail,4)
            vx,vy = cam_x+screen_width/zoom,cam_y+screen_height/zoom
            visible = np.flatnonzero((road_ranks<=detail) & (road_bounds[:,2]>=cam_x) & (road_bounds[:,0]<=vx) & (road_bounds[:,3]>=cam_y) & (road_bounds[:,1]<=vy))
            for idx in visible:
                rank,pts,_ = road_vectors[idx]
                points = [world_to_screen(p) for p in pts]
                width = 3 if rank==0 else 2 if rank<=2 else 1
                color = ((227,225,210,175) if rank<=2 else (211,213,213,125)) if USE_SAT else ((110,119,131,255) if rank<=2 else (166,174,180,255))
                if width==1:
                    pygame.draw.aalines(road_layer,color,False,points)
                else:
                    pygame.draw.lines(road_layer,color,False,points,width)
                    pygame.draw.aalines(road_layer,color,False,points)
            road_render_key = rkey
        map_surface.blit(road_layer,(0,0))
    if USE_SAT and SHOW_LABELS:
        render_labels(camera)
        map_surface.blit(label_layer,(0,0))
    render_key = key


def draw_grid():
    render_map()
    screen.blit(map_surface,(0,0))


@lru_cache(maxsize=50000)
def road_points(u, v):
    # Une seule route entre deux sommets : celle de longueur minimale.
    road_geometry = shortest_edge(G, u, v).get('geometry')
    if isinstance(road_geometry, LineString) and not road_geometry.is_empty:
        points = [(normalize(x, minx, maxx, 0, screen_width),
                   normalize(y, miny, maxy, 0, screen_height))
                  for x, y in road_geometry.coords]
        # Respecter le sens u -> v, meme si la geometrie est inversee.
        if math.dist(points[-1], pos[u]) < math.dist(points[0], pos[u]):
            points.reverse()
        return points
    return [pos[u], pos[v]]


def draw_path(path, color):
    global vehicle_path_updated, vehicle_path, current_vehicle_pos_index

    for u, v in zip(path[:-1], path[1:]):
        road_coords = road_points(u, v)
        points = [world_to_screen(p) for p in road_coords]
        pygame.draw.lines(screen, (24,30,35), False, points, 8)
        pygame.draw.lines(screen, color, False, points, 5)
        pygame.draw.aalines(screen, color, False, points)
        if not vehicle_path_updated:
            for a, b in zip(road_coords[:-1], road_coords[1:]):
                vehicle_path.extend(get_interpolated_positions(a, b))
    vehicle_path_updated = True

def get_interpolated_positions(start, end, steps=10):
    sx, sy = start[0], start[1]
    ex, ey = end[0], end[1]
    return [((sx + (ex - sx) * i / steps), (sy + (ey - sy) * i / steps)) for i in range(steps + 1)]


def calculate_direction(x1, y1, x2, y2):
    global directions
    angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
    if angle < 0:
        angle += 360
    closest_angle = min(directions, key=lambda x: abs((x - angle + 180) % 360 - 180))
    return closest_angle


def clear_trace():
    screen.blit(map_surface, (0, 0))


def reset_trace():
    global traces, trace_complete, path, compare_paths_enabled
    global comparison_cache, trace_error, vehicle_path_updated, current_vehicle_pos_index
    comparison_cache = None
    trace_error = None
    vehicle_path.clear()
    vehicle_path_updated = False
    current_vehicle_pos_index = 0
    traces = {
        'dijkstra': trace_dijkstra(G, start, end),
        'greedy_bfs': trace_greedy_bfs(start, end, G),
        'a_star': trace_a_star(G, start, end),
        'bellman_ford': trace_bellman_ford(G, start, end),
        'bfs': trace_bfs(G, start, end),
        'dfs': trace_dfs(G, start, end)
    }
    trace_complete = False
    path = []
    compare_paths_enabled = False


def reverse_normalize(val, min_val, max_val, new_min, new_max):
    if (new_max - new_min) == 0:
        return (min_val + max_val) / 2
    return (val - new_min) / (new_max - new_min) * (max_val - min_val) + min_val


def calculate_total_distance(G, path):
    if not path:
        return None  # Destination inaccessible, pas 0 metre.
    return sum(edge_cost(shortest_edge(G, u, v))
               for u, v in zip(path[:-1], path[1:]))


def compare_paths(screen, G, start, end):
    traces_local = {
        'dijkstra': trace_dijkstra(G, start, end),
        'greedy_bfs': trace_greedy_bfs(start, end, G),
        'a_star': trace_a_star(G, start, end),
        'bellman_ford': trace_bellman_ford(G, start, end),
        'bfs': trace_bfs(G, start, end),
        'dfs': trace_dfs(G, start, end)
    }
    paths, stats = {}, {}
    for algo, trace_obj in traces_local.items():
        start_time = perf_counter()
        try:
            while True:
                next(trace_obj)
        except StopIteration as result:
            paths[algo] = result.value or []
        except ValueError as error:
            print(f"Error in algorithm {algo}: {error}")
            paths[algo] = []
        time_elapsed = (perf_counter() - start_time) * 1000
        stats[algo] = {'distance': calculate_total_distance(G, paths[algo]),
                       'time': time_elapsed}
    return paths, stats

def change_algorithm(name):
    global algorithm, current_page, trace_complete

    reset_trace()
    current_page = "visualizer"

    if name == "Dijkstra's":
        algorithm = "dijkstra"
    elif name == "GBFS (Greedy BFS)":
        algorithm = "greedy_bfs"
    elif name == "A* (A-Star)":
        algorithm = "a_star"
    elif name == "BFS (Breadth First Search)":
        algorithm = "bfs"
    elif name == "DFS (Depth First Search)":
        algorithm = "dfs"
    elif name == "Bellman-Ford":
        algorithm = "bellman_ford"


def display_legend(screen, algorithm_colors, active_algorithm, stats_dict):
    global BUTTON_BG_COLOR

    legend_surface_width = 350
    legend_surface_height = 25 * len(algorithm_colors) + 20
    legend_surface = pygame.Surface((legend_surface_width, legend_surface_height), pygame.SRCALPHA)

    border_width = 2
    pygame.draw.rect(legend_surface, (228, 177, 240, 128 + 64), legend_surface.get_rect(), border_radius=6)
    pygame.draw.rect(legend_surface, HEADING_TEXT_COLOR, legend_surface.get_rect(), border_width, border_radius=6)

    font_inactive = pygame.font.SysFont(None, 24)
    font_active = pygame.font.SysFont(None, 28)

    y_offset = 10
    for algorithm, color in algorithm_colors.items():
        distance = stats_dict.get(algorithm, {}).get('distance', 0)
        time_elapsed = stats_dict.get(algorithm, {}).get('time', 0)
        try:
            dist_text = f"{distance/1000:.2f} km" if distance > 1000 else f"{distance:.2f} m"
        except Exception:
            dist_text = "N/A"
        try:
            time_text = f"{time_elapsed/1000:.2f} s" if time_elapsed >= 1000 else f"{time_elapsed:.2f} ms"
        except Exception:
            time_text = "N/A"

        if algorithm == active_algorithm:
            pygame.draw.rect(legend_surface, color, (10, y_offset, 20, 20), border_radius=25)
            text_surface = font_active.render(algorithm.replace('_', ' ').title(), True, HEADING_TEXT_COLOR)
            dist_surface = font_inactive.render(dist_text, True, HEADING_TEXT_COLOR)
            time_surface = font_inactive.render(time_text, True, HEADING_TEXT_COLOR)
        else:
            pygame.draw.rect(legend_surface, color, (10 + (20 // 4), y_offset + (20 // 4), 20 // 2, 20 // 2), border_radius=25)
            text_surface = font_inactive.render(algorithm.replace('_', ' ').title(), True, HEADING_TEXT_COLOR)
            dist_surface = font_inactive.render(dist_text, True, HEADING_TEXT_COLOR)
            time_surface = font_inactive.render(time_text, True, HEADING_TEXT_COLOR)

        text_rect = text_surface.get_rect(topleft=(40, y_offset))
        dist_rect = dist_surface.get_rect(topright=(legend_surface.get_width() - 10, y_offset))
        time_rect = time_surface.get_rect(topright=(legend_surface.get_width() - 10 - 80 - 10, y_offset))

        pygame.draw.rect(legend_surface, HEADING_TEXT_COLOR, (10, y_offset, 20, 20), border_width // 2, border_radius=25)
        legend_surface.blit(text_surface, text_rect)
        legend_surface.blit(dist_surface, dist_rect)
        legend_surface.blit(time_surface, time_rect)
        y_offset += 25

    screen_width_local, screen_height_local = screen.get_size()
    screen.blit(legend_surface, (10, screen_height_local - legend_surface_height - 10))


def display_instructions_OR_map_heading_section(screen):
    global calgary_font, BUTTON_BG_COLOR, compare_paths_enabled, algorithm

    map_heading_surface = pygame.Surface((300, 50), pygame.SRCALPHA)
    if compare_paths_enabled:
        screen.blit(ribbon_label_image_short, (screen_width / 2 - ribbon_label_image_short.get_size()[0] / 2, 20))
        map_heading_text_surface = calgary_font.render("Comparison Mode On", True, HEADING_TEXT_COLOR)
    else:
        pygame.draw.rect(map_heading_surface, BUTTON_BG_COLOR[:3] + (128 + 64,), map_heading_surface.get_rect(), border_radius=12)
        pygame.draw.rect(map_heading_surface, (0, 0, 0), map_heading_surface.get_rect(), 2, border_radius=12)
        map_heading_text_surface = calgary_font.render(algorithm.replace('_', ' ').title() + " Algorithm", True, (255, 255, 255))
    map_heading_text_rect = map_heading_text_surface.get_rect()
    map_heading_text_rect.center = (map_heading_surface.get_size()[0] // 2, map_heading_surface.get_size()[1] // 2)
    map_heading_surface.blit(map_heading_text_surface, map_heading_text_rect)

    screen.blit(map_heading_surface, (screen_width // 2 - 300 // 2, 20))

    instructions = [
        "[R] : Return to Menu",
        "[Arrow - Up/Down] : Switch Algorithm",
        "[Click a node] : Exit Comparison Mode"
    ]
    y_offset = 10
    font = pygame.font.SysFont(None, 24)
    info_section_width, info_section_height = 350, 25 * len(instructions) + 20
    info_section_surface = pygame.Surface((info_section_width, info_section_height), pygame.SRCALPHA)
    pygame.draw.rect(info_section_surface, (228, 177, 240, 128 + 64), info_section_surface.get_rect(), border_radius=6)
    pygame.draw.rect(info_section_surface, HEADING_TEXT_COLOR, info_section_surface.get_rect(), 2, border_radius=6)
    for instruction in instructions:
        info_section_text_surface = font.render(instruction, True, HEADING_TEXT_COLOR)
        info_section__text_rect = info_section_text_surface.get_rect(topleft=(10, y_offset))
        y_offset += 25
        info_section_surface.blit(info_section_text_surface, info_section__text_rect)
    if compare_paths_enabled:
        screen.blit(info_section_surface, (screen_width - info_section_surface.get_size()[0] - 10, screen_height - info_section_surface.get_size()[1] - 10))



zoom = 1.0
cam_x, cam_y = 0.0, 0.0
MIN_ZOOM, MAX_ZOOM = 1.0, 64.0


def clamp_camera():
    global cam_x, cam_y
    vw, vh = screen_width / zoom, screen_height / zoom
    cam_x = max(0, min(cam_x, screen_width - vw))
    cam_y = max(0, min(cam_y, screen_height - vh))


def zoom_at(mx, my, factor):
    global zoom, cam_x, cam_y
    wx, wy = cam_x + mx / zoom, cam_y + my / zoom
    zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom * factor))
    cam_x, cam_y = wx - mx / zoom, wy - my / zoom
    clamp_camera()


def reset_camera():
    global zoom, cam_x, cam_y
    zoom, cam_x, cam_y = 1.0, 0.0, 0.0


def screen_to_world(mx, my):
    return cam_x + mx / zoom, cam_y + my / zoom


def present_world():
    # Le zoom est applique aux vecteurs, jamais a la fenetre finale.
    display.blit(screen,(0,0))

def algo_visualizer():
    global trace_complete, running, compare_paths_enabled, traces, start, end, path, compare_paths_current_index, current_page, COLORS
    global vehicle_path_updated, vehicle_path, current_vehicle_pos_index, algorithm, cam_x, cam_y
    global comparison_cache, trace_error, USE_SAT, SHOW_ROADS, SHOW_LABELS

    legend_info = None

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

        elif event.type == pygame.MOUSEWHEEL:
            mx, my = pygame.mouse.get_pos()
            zoom_at(mx, my, 1.10 ** event.y)

        elif event.type == pygame.MOUSEMOTION:
            if event.buttons[1]:   # glisser avec le bouton du milieu
                cam_x -= event.rel[0] / zoom
                cam_y -= event.rel[1] / zoom
                clamp_camera()

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1,3):
            wx,wy = screen_to_world(*event.pos)
            # Le sommet reellement le plus proche, rayon constant a l'ecran.
            delta = node_xy - (wx,wy)
            d2 = np.einsum('ij,ij->i',delta,delta)
            idx = int(d2.argmin())
            if d2[idx] <= (18/zoom)**2:
                if event.button == 1: start = node_ids[idx]
                else: end = node_ids[idx]
                reset_trace()

        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_c:
                compare_paths_enabled = True
                try:
                    compare_paths_current_index = list(traces.keys()).index(algorithm)
                except ValueError:
                    compare_paths_current_index = 0
            elif event.key == pygame.K_UP:
                compare_paths_current_index = (compare_paths_current_index - 1) % max(1, len(traces))
            elif event.key == pygame.K_DOWN:
                compare_paths_current_index = (compare_paths_current_index + 1) % max(1, len(traces))
            elif event.key == pygame.K_r:
                current_page = "menu"
            elif event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                zoom_at(screen_width / 2, screen_height / 2, 1.3)
            elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                zoom_at(screen_width / 2, screen_height / 2, 1 / 1.3)
            elif event.key == pygame.K_0:
                reset_camera()
            elif event.key == pygame.K_t:
                USE_SAT = not USE_SAT
            elif event.key == pygame.K_v:
                SHOW_ROADS = not SHOW_ROADS
            elif event.key == pygame.K_l:
                SHOW_LABELS = not SHOW_LABELS

    # Deplacement au clavier (W A S D)
    keys = pygame.key.get_pressed()
    step = 12 / zoom
    if keys[pygame.K_a]:
        cam_x -= step
    if keys[pygame.K_d]:
        cam_x += step
    if keys[pygame.K_w]:
        cam_y -= step
    if keys[pygame.K_s]:
        cam_y += step
    clamp_camera()

    draw_grid()

    if not trace_complete and not compare_paths_enabled:
        try:
            # Regrouper quelques etapes sur les grandes zones, tout en
            # conservant une animation progressive. Bellman-Ford yield par passe.
            budget = perf_counter() + 0.006
            batch = 64 if RADIUS_KM >= 10 and algorithm != 'bellman_ford' else 1
            for _ in range(batch):
                visited, predecessors = next(traces[algorithm])
                if perf_counter() >= budget: break
            for node in visited:
                parent = predecessors.get(node)
                if parent is not None:
                    points = road_points(parent, node)
                    projected = [world_to_screen(p) for p in points]
                    if max(p[0] for p in projected)<0 or min(p[0] for p in projected)>screen_width or max(p[1] for p in projected)<0 or min(p[1] for p in projected)>screen_height: continue
                    pygame.draw.lines(screen, TRACE_COLOR, False, projected, 2)
        except StopIteration as result:
            # La decouverte de end ne signifie pas toujours un chemin optimal.
            # Attendre le return du generateur (fin correcte de l'algorithme).
            path[:] = result.value or []
            trace_complete = True
        except ValueError as error:
            trace_error = str(error)
            path[:] = []
            trace_complete = True

    if trace_complete and not compare_paths_enabled:
        clear_trace()
        if path:
            draw_path(path, COLORS.get(algorithm, TRACE_COLOR))
            draw_vehicle_movement()

    if compare_paths_enabled:
        # Calculer une seule fois pour les memes points de depart et d'arrivee.
        if comparison_cache is None:
            comparison_cache = compare_paths(screen, G, start, end)
        paths, stats = comparison_cache
        path_items = list(paths.items())
        compare_paths_current_index_mod = compare_paths_current_index % len(path_items)
        algo, selected_path = path_items[compare_paths_current_index_mod]
        clear_trace()
        if selected_path:
            draw_path(selected_path, COLORS.get(algo, TRACE_COLOR))
        legend_info = (algo, stats)

    for node,marker in ((start,start_marker_image),(end,end_marker_image)):
        px,py = world_to_screen(pos[node])
        screen.blit(marker,(px-marker.get_width()//2,py-marker.get_height()))

    present_world()
    mode = ('Satellite + labels' if SHOW_LABELS else 'Satellite') if USE_SAT else 'OpenStreetMap Standard'
    credits = ' | Esri World Imagery' if USE_SAT else ''
    text = map_font.render(f'{mode} | Zoom {zoom:.1f}x | T: map | V: roads | L: labels | © OpenStreetMap contributors{credits}',True,(240,240,240))
    rect = text.get_rect(midbottom=(screen_width//2,screen_height-8))
    pygame.draw.rect(display,(27,33,38),rect.inflate(12,8),border_radius=4)
    display.blit(text,rect)

    if legend_info:
        display_legend(display, algorithm_colors=COLORS, active_algorithm=legend_info[0], stats_dict=legend_info[1])

    display_instructions_OR_map_heading_section(display)
    algo_map = {
        "dijkstra": "Dijkstra",
        "greedy_bfs": "Greedy-BFS",
        "a_star": "A-Star",
        "bellman_ford": "Bellman-Ford",
        "bfs": "BFS",
        "dfs": "DFS"
    }
    active_algo = legend_info[0] if legend_info else algorithm
    draw_complexity_info(display, algo_map.get(active_algo, active_algo), comparison=bool(legend_info))
    if (trace_complete and not path and not compare_paths_enabled) or (legend_info and not selected_path):
        message = (trace_error if not compare_paths_enabled else None) or "No path found"
        text = pygame.font.SysFont(None, 26).render(message, True, (255, 255, 255))
        rect = text.get_rect(midtop=(screen_width // 2, 82))
        pygame.draw.rect(display, (70, 30, 30), rect.inflate(16, 10), border_radius=5)
        display.blit(text, rect)


def draw_vehicle_movement():
    global current_vehicle_pos_index, vehicle_path, vehicle_images
    if not vehicle_path:
        return

    current_vehicle_pos_index = max(0, current_vehicle_pos_index)

    if current_vehicle_pos_index < len(vehicle_path) - 1:
        current_pos = vehicle_path[current_vehicle_pos_index]
        next_pos = vehicle_path[current_vehicle_pos_index + 1]
        direction = calculate_direction(current_pos[0], current_pos[1], next_pos[0], next_pos[1])
        vehicle_image_to_use = vehicle_images.get(direction, list(vehicle_images.values())[0])
    else:
        current_pos = vehicle_path[min(current_vehicle_pos_index, len(vehicle_path) - 1)]
        vehicle_image_to_use = vehicle_images.get(0, list(vehicle_images.values())[0])

    try:
        px,py = world_to_screen(current_pos)
        screen.blit(vehicle_image_to_use,
                    (px - vehicle_image_to_use.get_width() // 2,
                     py - vehicle_image_to_use.get_height() // 2))
    except Exception:
        pass

    current_vehicle_pos_index = (current_vehicle_pos_index + 1) % max(1, len(vehicle_path))


# Loading GIF frames
gif_filename = os.path.join("images", "map_animation.gif")
target_size = (300, 300)
frames = load_gif(gif_filename, target_size)
num_frames = len(frames)
frame_duration = 100
frame_index = 0
last_update = pygame.time.get_ticks()


# Main loop
current_page = "menu"
algorithm = 'dijkstra'
traces = {
    'dijkstra': trace_dijkstra(G, start, end),
    'greedy_bfs': trace_greedy_bfs(start, end, G),
    'a_star': trace_a_star(G, start, end),
    'bellman_ford': trace_bellman_ford(G, start, end),
    'bfs': trace_bfs(G, start, end),
    'dfs': trace_dfs(G, start, end)
}
trace_complete = False
trace_error = None
comparison_cache = None
path = []
clock = pygame.time.Clock()
compare_paths_enabled = False
try:
    compare_paths_current_index = list(traces.keys()).index(algorithm)
except Exception:
    compare_paths_current_index = 0

running = True
while running:
    if current_page == "menu":
        render_map()
        menu_screen_bg_image = map_surface
        menu_screen()
        credits = '© OpenStreetMap contributors' + (' | Esri World Imagery' if USE_SAT else '')
        attribution = map_font.render(credits,True,(255,255,255))
        ar = attribution.get_rect(bottomright=(screen_width-10,screen_height-10))
        pygame.draw.rect(screen,(27,33,38),ar.inflate(12,8),border_radius=4)
        screen.blit(attribution,ar)
        display.blit(screen, (0, 0))
    elif current_page == "visualizer":
        algo_visualizer()

    pygame.display.flip()
    clock.tick(60)

satellite_tiles.close()
osm_tiles.close()
pygame.quit()