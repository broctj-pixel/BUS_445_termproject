"""
BUS 445 | Network-Based AI Adoption Diffusion Simulation

Compares simulated AI-adoption diffusion strategies across the Krackhardt
High-Tech managers' advice network. Adoption is simulated, not observed.
"""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd

NODES_MEMBER = "Krackhardt-High-Tech-main/Dataset/Krackhardt-High-Tech_nodes.txt"
EDGES_MEMBER = "Krackhardt-High-Tech-main/Dataset/Krackhardt-High-Tech_multiplex.edges"


def locate_dataset(user_path: str | None = None) -> Path:
    """Find the dataset ZIP without a machine-specific path."""
    if user_path:
        path = Path(user_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Dataset ZIP not found: {path}")
        return path

    here = Path(__file__).resolve().parent
    candidates = [
        here / "BUS_445_termproject" / "Krackhardt-High-Tech-main.zip",
        here / "Krackhardt-High-Tech-main.zip",
        here.parent / "BUS_445_termproject" / "Krackhardt-High-Tech-main.zip",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    matches = list(here.rglob("Krackhardt-High-Tech-main.zip"))
    if matches:
        return matches[0]
    raise FileNotFoundError(
        "Could not find Krackhardt-High-Tech-main.zip. Place it in "
        "'BUS_445_termproject/' or pass --data path/to/file.zip."
    )


def load_advice_network(zip_path: Path) -> nx.DiGraph:
    """Load layer 1 (advice), consistent with the corrected notebook."""
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        if NODES_MEMBER not in names or EDGES_MEMBER not in names:
            raise ValueError("ZIP does not contain the expected Krackhardt dataset files.")
        with archive.open(NODES_MEMBER) as file:
            nodes = pd.read_csv(file, sep=r"\s+")
        with archive.open(EDGES_MEMBER) as file:
            edges = pd.read_csv(
                file, sep=r"\s+", header=None,
                names=["layer", "source", "target", "weight"]
            )

    if "nodeID" not in nodes.columns:
        raise ValueError("Node file must contain a nodeID column.")

    advice = edges.loc[edges["layer"] == 1].copy()
    graph = nx.DiGraph()
    graph.add_nodes_from(int(value) for value in nodes["nodeID"])
    for _, row in advice.iterrows():
        source, target = int(row["source"]), int(row["target"])
        if source in graph and target in graph and source != target:
            graph.add_edge(source, target, weight=float(row["weight"]))

    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        raise ValueError("Advice network is empty; check the ZIP and layer selection.")
    return graph


def choose_seeds(strategy: str, graph: nx.DiGraph, count: int,
                 rng: np.random.Generator) -> list[int]:
    """Choose initial AI champions using centrality or random selection."""
    nodes = list(graph.nodes())
    if strategy == "Random":
        return list(rng.choice(nodes, size=count, replace=False))
    if strategy == "Degree centrality":
        scores = nx.degree_centrality(graph.to_undirected())
    elif strategy == "Betweenness centrality":
        scores = nx.betweenness_centrality(graph.to_undirected(), normalized=True)
    elif strategy == "Trusted advisors (in-degree)":
        scores = nx.in_degree_centrality(graph)
    else:
        raise ValueError(f"Unknown strategy: {strategy}")
    return sorted(nodes, key=lambda node: (-scores[node], node))[:count]


def run_cascade(graph: nx.Graph, seeds: list[int], probability: float,
                max_rounds: int, rng: np.random.Generator) -> list[int]:
    """
    Independent-cascade model on undirected advice ties.
    Each newly active manager gets one chance to activate each inactive neighbor.
    """
    active = set(seeds)
    frontier = set(seeds)
    counts = [len(active)]
    for _ in range(max_rounds):
        newly_active = set()
        for source in frontier:
            for target in graph.neighbors(source):
                if target not in active and rng.random() < probability:
                    newly_active.add(target)
        newly_active -= active
        active.update(newly_active)
        frontier = newly_active
        counts.append(len(active))
        if not frontier:
            break
    while len(counts) < max_rounds + 1:
        counts.append(len(active))
    return counts


def simulate(graph: nx.DiGraph, seed_count: int = 3, probability: float = 0.25,
             runs: int = 300, max_rounds: int = 10,
             random_seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare centrality-led strategies with random seed selection."""
    if not 0 <= probability <= 1:
        raise ValueError("Adoption probability must be between 0 and 1.")
    if not 1 <= seed_count <= graph.number_of_nodes():
        raise ValueError("Seed count must be between 1 and the number of managers.")
    if runs < 1 or max_rounds < 1:
        raise ValueError("Runs and max rounds must be positive.")

    undirected = graph.to_undirected()
    strategies = [
        "Degree centrality",
        "Betweenness centrality",
        "Trusted advisors (in-degree)",
        "Random",
    ]
    rng = np.random.default_rng(random_seed)
    records = []

    for strategy in strategies:
        fixed_seeds = None if strategy == "Random" else choose_seeds(
            strategy, graph, seed_count, rng
        )
        trajectories = []
        for _ in range(runs):
            seeds = fixed_seeds if fixed_seeds is not None else choose_seeds(
                strategy, graph, seed_count, rng
            )
            trajectories.append(
                run_cascade(undirected, seeds, probability, max_rounds, rng)
            )
        average = np.mean(trajectories, axis=0)
        for round_number, adopters in enumerate(average):
            records.append({
                "Strategy": strategy,
                "Round": round_number,
                "Mean_Adopters": round(float(adopters), 3),
                "Mean_Adoption_Rate": round(float(adopters) / graph.number_of_nodes(), 4),
            })

    results = pd.DataFrame(records)
    summary = (
        results.loc[results["Round"] == max_rounds,
                    ["Strategy", "Mean_Adopters", "Mean_Adoption_Rate"]]
        .sort_values("Mean_Adoption_Rate", ascending=False)
        .reset_index(drop=True)
    )
    return results, summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare simulated AI-adoption diffusion strategies."
    )
    parser.add_argument("--data", help="Optional path to the dataset ZIP.")
    parser.add_argument("--seeds", type=int, default=3,
                        help="Number of initial manager champions (default: 3).")
    parser.add_argument("--probability", type=float, default=0.25,
                        help="Illustrative per-tie adoption probability (default: 0.25).")
    parser.add_argument("--runs", type=int, default=300,
                        help="Monte Carlo runs per strategy (default: 300).")
    parser.add_argument("--rounds", type=int, default=10,
                        help="Maximum diffusion rounds (default: 10).")
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    zip_path = locate_dataset(args.data)
    graph = load_advice_network(zip_path)
    results, summary = simulate(
        graph, args.seeds, args.probability, args.runs,
        args.rounds, args.random_state
    )

    output_dir = Path(__file__).resolve().parent
    csv_path = output_dir / "BUS445_AI_Adoption_Diffusion_Results.csv"
    plot_path = output_dir / "BUS445_AI_Adoption_Diffusion.png"
    results.to_csv(csv_path, index=False)

    plt.figure(figsize=(10, 6))
    for strategy, group in results.groupby("Strategy"):
        plt.plot(group["Round"], group["Mean_Adoption_Rate"] * 100,
                 marker="o", linewidth=2, label=strategy)
    plt.xlabel("Diffusion round")
    plt.ylabel("Mean simulated adoption (%)")
    plt.title("Simulated AI Adoption Across Manager Advice Network")
    plt.ylim(0, 100)
    plt.xticks(range(args.rounds + 1))
    plt.grid(alpha=0.25)
    plt.legend()
    plt.tight_layout()
    plt.savefig(plot_path, dpi=300, bbox_inches="tight")
    plt.show()

    print("\nNETWORK")
    print(f"Managers: {graph.number_of_nodes()}")
    print(f"Directed advice ties: {graph.number_of_edges()}")
    print(f"Simulation runs per strategy: {args.runs}")
    print(f"Initial champions per run: {args.seeds}")
    print(f"Illustrative adoption probability per tie: {args.probability:.0%}")
    print(f"\nMEAN FINAL ADOPTION AFTER {args.rounds} ROUNDS")
    print(summary.to_string(index=False, formatters={
        "Mean_Adoption_Rate": lambda value: f"{value:.1%}"
    }))
    print(f"\nSaved: {csv_path.name} and {plot_path.name}")
    print("\nReminder: these are simulated outcomes, not observed AI-adoption data.")


if __name__ == "__main__":
    main()
