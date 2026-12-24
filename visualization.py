import heapq
import math
from collections import deque
from itertools import count
from complexity import algorithm_complexities


def edge_cost(data):
    # OSMnx fournit length en metres. weight permet aussi les graphes de test.
    if 'length' in data:
        return float(data['length'])
    return float(data['weight'])


def shortest_edge(G, u, v):
    """Choisir le meme arc pour le calcul, la distance et le dessin."""
    data = G.get_edge_data(u, v)
    if G.is_multigraph():
        return min(data.values(), key=edge_cost)
    return data


def heuristic_fn(node_a, node_b, G):
    """Distance a vol d'oiseau en metres (grand cercle, comme OSMnx)."""
    a, b = G.nodes[node_a], G.nodes[node_b]
    if not all(k in a and k in b for k in ('x', 'y')):
        return 0.0
    lat1, lat2 = math.radians(a['y']), math.radians(b['y'])
    dlat = lat2 - lat1
    dlon = math.radians(b['x'] - a['x'])
    h = math.sin(dlat / 2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon / 2)**2
    return 2 * 6371009 * math.asin(math.sqrt(min(1.0, max(0.0, h))))


def reconstruct_path(predecessors, start, end):
    if end not in predecessors:
        return []
    path, seen = [], set()
    current = end
    while current is not None:
        if current in seen:
            raise ValueError('Cycle in predecessors')
        seen.add(current)
        path.append(current)
        if current == start:
            return path[::-1]
        current = predecessors.get(current)
    return []


# Chaque generateur transmet les etapes avec yield et renvoie le chemin
# valide avec return. main.py le recupere via StopIteration.value.
def trace_greedy_bfs(start, goal, G):
    visited = {}
    predecessors = {start: None}
    order = count()
    open_heap = [(heuristic_fn(start, goal, G), next(order), start)]
    while open_heap:
        h_cur, _, current = heapq.heappop(open_heap)
        visited[current] = h_cur
        yield visited, predecessors
        if current == goal:
            return reconstruct_path(predecessors, start, goal)
        for neighbor in G.neighbors(current):
            # Marquer a l'insertion evite les doublons et les parents ecrases.
            if neighbor not in predecessors:
                predecessors[neighbor] = current
                heapq.heappush(open_heap, (heuristic_fn(neighbor, goal, G), next(order), neighbor))
    return []


def manhattan(a, b):
    return abs(a.x - b.x) + abs(a.y - b.y)


def trace_dijkstra(G, start, end):
    distances = {start: 0.0}
    visited = {}
    predecessors = {start: None}
    order = count()
    queue = [(0.0, next(order), start)]
    while queue:
        cost, _, current = heapq.heappop(queue)
        if cost != distances[current] or current in visited:
            continue
        visited[current] = cost
        yield visited, predecessors
        # Le sommet est definitif seulement lorsqu'il sort du tas.
        if current == end:
            return reconstruct_path(predecessors, start, end)
        for neighbor in G.neighbors(current):
            weight = edge_cost(shortest_edge(G, current, neighbor))
            if weight < 0:
                raise ValueError('Dijkstra requires non-negative weights')
            new_cost = cost + weight
            if new_cost < distances.get(neighbor, math.inf):
                distances[neighbor] = new_cost
                predecessors[neighbor] = current
                heapq.heappush(queue, (new_cost, next(order), neighbor))
    return []


def trace_a_star(G, start, end):
    # Les longueurs OSMnx sont des sommes de distances de grand cercle.
    # Une petite marge conserve une borne inferieure face aux arrondis.
    # Sur un graphe sans coordonnees, h=0 et A* se comporte comme Dijkstra.
    def heuristic(node):
        return 0.999 * heuristic_fn(node, end, G)

    distances = {start: 0.0}
    visited = {}
    predecessors = {start: None}
    order = count()
    open_set = [(heuristic(start), next(order), 0.0, start)]
    while open_set:
        _, _, cost, current = heapq.heappop(open_set)
        if cost != distances[current]:
            continue
        if current in visited and cost >= visited[current]:
            continue
        visited[current] = cost
        yield visited, predecessors
        if current == end:
            return reconstruct_path(predecessors, start, end)
        for neighbor in G.neighbors(current):
            weight = edge_cost(shortest_edge(G, current, neighbor))
            if weight < 0:
                raise ValueError('A* requires non-negative weights')
            tentative_g_score = cost + weight
            if tentative_g_score < distances.get(neighbor, math.inf):
                distances[neighbor] = tentative_g_score
                predecessors[neighbor] = current
                priority = tentative_g_score + heuristic(neighbor)
                heapq.heappush(open_set, (priority, next(order), tentative_g_score, neighbor))
    return []


def trace_bellman_ford(G, start, end):
    distance = {node: math.inf for node in G.nodes}
    distance[start] = 0.0
    predecessors = {start: None}
    visited = {start: 0.0}
    yield visited, predecessors
    # Jusqu'a V-1 passes, avec arret anticipe seulement sans amelioration.
    for _ in range(len(G.nodes) - 1):
        changed = False
        for u, v, data in G.edges(data=True):
            weight = edge_cost(data)
            if distance[u] + weight < distance[v]:
                distance[v] = distance[u] + weight
                predecessors[v] = u
                visited[v] = distance[v]
                changed = True
        yield visited, predecessors
        if not changed:
            break
    # Verifier les cycles negatifs accessibles avant de renvoyer le chemin.
    for u, v, data in G.edges(data=True):
        if distance[u] + edge_cost(data) < distance[v]:
            raise ValueError('Graph contains a reachable negative weight cycle')
    return reconstruct_path(predecessors, start, end)


def trace_bfs(G, start, end):
    queue = deque([start])
    visited = {start: 0}
    predecessors = {start: None}
    yield visited, predecessors
    while queue:
        current = queue.popleft()
        if current == end:
            return reconstruct_path(predecessors, start, end)
        for neighbor in G.neighbors(current):
            if neighbor not in visited:
                visited[neighbor] = visited[current] + 1
                predecessors[neighbor] = current
                queue.append(neighbor)
                yield visited, predecessors
                # En BFS, la premiere decouverte garantit le minimum d'arcs.
                if neighbor == end:
                    return reconstruct_path(predecessors, start, end)
    return []


def trace_dfs(G, start, end):
    visited = {start: 0}
    predecessors = {start: None}
    # Pile d'iterateurs : exploration d'une branche avant ses voisines.
    stack = [(start, iter(G.neighbors(start)))]
    yield visited, predecessors
    if start == end:
        return [start]
    while stack:
        current, neighbors = stack[-1]
        try:
            neighbor = next(neighbors)
        except StopIteration:
            stack.pop()
            continue
        if neighbor in visited:
            continue
        visited[neighbor] = visited[current] + 1
        predecessors[neighbor] = current
        yield visited, predecessors
        if neighbor == end:
            return reconstruct_path(predecessors, start, end)
        stack.append((neighbor, iter(G.neighbors(neighbor))))
    return []


def draw_complexity_info(screen, algorithm_name, comparison=False):
    import pygame
    if algorithm_name not in algorithm_complexities:
        return

    # Fonts
    heading_font = pygame.font.SysFont("consolas", 22, bold=True)
    body_font = pygame.font.SysFont("consolas", 20)

    # Text surfaces (white for better readability)
    algo_text = heading_font.render(f"Algorithm: {algorithm_name}", True, (255, 255, 255))
    time_text = body_font.render(f"Time Complexity: {algorithm_complexities[algorithm_name]['time']}", True, (255, 255, 255))
    space_text = body_font.render(f"Space Complexity: {algorithm_complexities[algorithm_name]['space']}", True, (255, 255, 255))

    texts = [algo_text, time_text, space_text]

    # Auto box width and height (fit to content + padding)
    padding_x, padding_y = 15, 12
    width = max(t.get_width() for t in texts) + 2 * padding_x
    height = sum(t.get_height() for t in texts) + (len(texts) - 1) * 6 + 2 * padding_y  # added line spacing

    # Box surface with border radius and darker purple bg
    box = pygame.Surface((width, height), pygame.SRCALPHA)
    box.fill((0, 0, 0, 0))  # transparent base

    bg_color = (111, 66, 193, 200)  # darker vibrant purple with alpha
    border_color = (200, 160, 255)  # lighter purple border

    pygame.draw.rect(box, bg_color, box.get_rect(), border_radius=8)
    pygame.draw.rect(box, border_color, box.get_rect(), 2, border_radius=8)

    # Blit text with spacing inside the box
    y = padding_y
    for t in texts:
        box.blit(t, (padding_x, y))
        y += t.get_height() + 6  # vertical spacing

    # Place bottom-left corner
    screen.blit(box, (screen.get_width() - width - 20, 85) if comparison else (20, screen.get_height() - height - 20))
