"""Connected components and lattice winding of finite periodic quotient graphs."""

from collections import deque
from math import gcd

import numpy as np

from molecule_editor.core.parser_progress import check_parser_cancelled


def translation_rank_basis(vectors):
    """Return primitive independent lattice directions, with deterministic signs."""
    candidates = set()
    for vector in vectors:
        values = tuple(int(value) for value in vector)
        if len(values) != 3:
            raise ValueError("A lattice translation must have three integers.")
        divisor = gcd(gcd(abs(values[0]), abs(values[1])), abs(values[2]))
        if divisor == 0:
            continue
        primitive = tuple(value // divisor for value in values)
        first = next(value for value in primitive if value)
        if first < 0:
            primitive = tuple(-value for value in primitive)
        candidates.add(primitive)
    basis = []
    for vector in sorted(candidates, key=lambda value: (sum(abs(x) for x in value), value)):
        if not basis:
            basis.append(vector)
        elif len(basis) == 1 and any(np.cross(basis[0], vector)):
            basis.append(vector)
        elif len(basis) == 2 and int(np.dot(np.cross(basis[0], basis[1]), vector)):
            basis.append(vector)
        if len(basis) == 3:
            break
    return [list(vector) for vector in basis]


def periodic_graph_components(node_count, edges, *, options=None):
    """Find components of edges (a, b, cell_shift) and their nonzero cycle shifts."""
    if type(node_count) is not int or node_count < 0:
        raise ValueError("Periodic graph node count must be nonnegative.")
    adjacency = [[] for _ in range(node_count)]
    for a, b, shift in edges:
        if (type(a) is not int or type(b) is not int or not 0 <= a < node_count or not 0 <= b < node_count
                or len(shift) != 3 or any(type(value) is not int for value in shift)):
            raise ValueError("Invalid periodic graph edge.")
        displacement = tuple(shift)
        adjacency[a].append((b, displacement))
        adjacency[b].append((a, tuple(-value for value in displacement)))
    lifts = {}
    components = []
    for root in range(node_count):
        if root in lifts:
            continue
        check_parser_cancelled(options, phase="periodic_connectivity")
        lifts[root] = (0, 0, 0)
        queue = deque([root])
        nodes, cycles = [], []
        while queue:
            current = queue.popleft()
            nodes.append(current)
            if len(nodes) % 1024 == 0:
                check_parser_cancelled(options, phase="periodic_connectivity")
            for neighbor, shift in adjacency[current]:
                proposed = tuple(lifts[current][axis] + shift[axis] for axis in range(3))
                if neighbor not in lifts:
                    lifts[neighbor] = proposed
                    queue.append(neighbor)
                else:
                    cycle = tuple(proposed[axis] - lifts[neighbor][axis] for axis in range(3))
                    if any(cycle):
                        cycles.append(cycle)
        directions = translation_rank_basis(cycles)
        components.append({"nodes": sorted(nodes), "dimension": len(directions), "directions": directions})
    return components
