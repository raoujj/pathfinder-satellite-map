# Pathfinding Visualizer

A desktop app for exploring pathfinding algorithms on real-world road networks. Select two points on an interactive map, watch an algorithm search for a route, and compare its result with other algorithms.

![Pathfinding Visualizer demo](outputGif.gif)

## Features

- Explore six algorithms: Dijkstra, A* (A-Star), Greedy Best-First Search, Bellman-Ford, Breadth-First Search (BFS), and Depth-First Search (DFS).
- Visualize the search and final route on a real map, with an animated vehicle following the route.
- Compare routes, distances, and execution times across all six algorithms.
- Browse satellite imagery or OpenStreetMap tiles, with optional road and label overlays.
- Choose a map location and search radius when launching the app.

## Requirements

- Python 3.10 or newer
- Internet access to download the road network and map tiles

## Installation

Clone the repository and enter the project directory:

```bash
git clone https://github.com/R-Anurag/Pathfinding-Visualizer.git
cd Pathfinding-Visualizer
```

Create and activate a virtual environment, then install the dependencies:

```bash
python -m venv .venv
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

On macOS or Linux:

```bash
source .venv/bin/activate
```

Install the required packages and launch the visualizer:

```bash
python -m pip install -r requirements.txt
python main.py
```

The default map is Targa, Marrakech, Morocco, with a 20 km radius. The app downloads the driving network when it starts, so the initial load may take a little while.

## Usage

1. Choose an algorithm from the main menu.
2. In the map view, left-click a road node to set the start point and right-click a node to set the destination.
3. Watch the search and route animation. Press **C** to compare all algorithms; use **Up** and **Down** to view each result.

### Controls

| Input | Action |
| --- | --- |
| Left-click a road node | Set the start point |
| Right-click a road node | Set the destination |
| Mouse wheel | Zoom in or out |
| Middle-button drag | Pan the map |
| **W / A / S / D** | Pan the map |
| **+ / -** | Zoom in or out |
| **0** | Reset the map view |
| **C** | Compare algorithm routes and statistics |
| **Up / Down** | Cycle through algorithms in comparison mode |
| **T** | Toggle satellite imagery |
| **V** | Toggle the road overlay |
| **L** | Toggle map labels |
| **R** | Return to the algorithm menu |

## Selecting a location

Pass a place name and search radius on the command line:

```bash
python main.py --place "Paris, France" --radius-km 5
```

Available options:

| Option | Default | Description |
| --- | --- | --- |
| `--place` | `Targa, Marrakech, Maroc` | Place to geocode and display |
| `--radius-km` | `20` | Search area radius in kilometers |
| `--sat-zoom` | `13` | Minimum zoom level for satellite tiles (0–19) |
| `--no-satellite` | Off | Start with the OpenStreetMap tile layer instead |

For example, start without satellite imagery:

```bash
python main.py --place "Paris, France" --radius-km 5 --no-satellite
```

## Project files

| File | Purpose |
| --- | --- |
| `main.py` | Pygame interface, map rendering, and application entry point |
| `visualization.py` | Pathfinding algorithms and search visualization |
| `complexity.py` | Time and space complexity information shown in the app |
| `satellite.py` | Satellite and OpenStreetMap tile loading and caching |
| `make_backgrounds.py` | Utility for generating static map backgrounds |
| `requirements.txt` | Python dependencies |

## Map data and attribution

Road network and map data are provided by [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Satellite imagery is provided by [Esri World Imagery](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9). These services require an internet connection and are subject to their respective usage policies.
