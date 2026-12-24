# V = sommets, E = arcs. Espace auxiliaire, hors graphe et affichage.
algorithm_complexities = {
    "Dijkstra": {"time": "O((V + E) log(2 + E))", "space": "O(V + E)"},
    "Greedy-BFS": {"time": "O(E + V log V)", "space": "O(V)"},
    "A-Star": {"time": "O((V + E) log(2 + E))", "space": "O(V + E)"},
    "BFS": {"time": "O(V + E)", "space": "O(V)"},
    "DFS": {"time": "O(V + E)", "space": "O(V)"},
    "Bellman-Ford": {"time": "O(V * E)", "space": "O(V)"}
}
