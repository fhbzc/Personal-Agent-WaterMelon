"""Agglomerative clustering, and the tree it leaves behind.

The flat grouping answered "which of these states are one thing" and
stopped there. A user's work is not flat: a fortnight on one paper is a
handful of sittings on the scripts, a few on the figures and two on the
letter, and those three are one thing at one altitude and three at
another. A list of groups has to choose an altitude in advance - which is
what the similarity threshold was doing, quietly, for every group at once.

A tree does not choose. Every state is joined to its nearest neighbour,
then those pairs to theirs, all the way up to one root, and the height of
each join says how alike the two halves were. Cutting the tree at a height
gives the flat grouping back; the tree itself is every cut at once.

Average linkage, on cosine distance. Average rather than single (which
strings unrelated things into chains through one near-duplicate) or
complete (which refuses to join a large group to anything). It is the
usual choice for text and it is the one whose height means something a
reader can state: the average distance between the two halves.

Built with the nearest-neighbour chain algorithm, which is exact and does
n-1 merges in O(n^2) total rather than the O(n^3) of rescanning the matrix
each time. At four hundred states that is the difference between a
hundred and sixty thousand operations and sixty-four million, which is the
difference between a panel that draws and one that hangs.
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

#: How far apart two states with nothing in common are.
#:
#: Cosine distance runs 0 (the same direction) to 2 (opposite), but text
#: embeddings never oppose - the far end in practice is "unrelated", which
#: is 1. Kept as the ceiling so that a height can be read as a fraction.
FARTHEST = 1.0


class Merge:
    """One join: two children, and how far apart they were."""

    def __init__(self, left: int, right: int, height: float, size: int) -> None:
        self.left = left
        self.right = right
        self.height = height
        self.size = size


def cluster(count: int, distance: Dict[Tuple[int, int], float]
            ) -> List[Merge]:
    """Join everything into one tree, nearest pair first.

    `distance` holds the pairs that are closer than the ceiling; any pair
    missing from it is `FARTHEST` apart. That matters at four hundred
    states, where most pairs are unrelated and holding all eighty thousand
    of them costs more than the clustering.

    Returns the merges in the order they happened. Node numbers below
    `count` are the original states; from `count` upwards they are the
    merges themselves, so merge `i` is node `count + i` - the shape
    everything that draws a dendrogram expects.
    """
    if count <= 0:
        return []
    if count == 1:
        return []

    def apart(a: int, b: int) -> float:
        if a == b:
            return 0.0
        return distance.get((a, b) if a < b else (b, a), FARTHEST)

    #: The live clusters, by node number, and how many leaves each holds.
    #: Lance-Williams for average linkage needs only the sizes, which is
    #: why the members themselves are not carried here.
    live: Dict[int, int] = {index: 1 for index in range(count)}
    between: Dict[Tuple[int, int], float] = {}
    for (a, b), value in distance.items():
        between[(a, b) if a < b else (b, a)] = value

    def gap(a: int, b: int) -> float:
        if a == b:
            return 0.0
        return between.get((a, b) if a < b else (b, a), FARTHEST)

    merges: List[Merge] = []
    next_node = count
    chain: List[int] = []
    while len(live) > 1:
        if not chain:
            chain.append(next(iter(live)))
        # Walk to the nearest neighbour, and to its nearest neighbour,
        # until two of them are each other's - which is a pair that any
        # order of merging would have joined, so joining it now is the
        # same answer for less work.
        while True:
            node = chain[-1]
            nearest, best = None, None
            for other in live:
                if other == node:
                    continue
                span = gap(node, other)
                # Ties go to the lower node number, so the same states in
                # the same state give the same tree.
                if best is None or span < best or (span == best
                                                   and other < (nearest or 0)):
                    nearest, best = other, span
            if nearest is None:
                break
            if len(chain) > 1 and nearest == chain[-2]:
                break
            chain.append(nearest)
        if nearest is None:
            break
        left, right = chain.pop(), chain.pop()
        height = gap(left, right)
        size = live[left] + live[right]
        merges.append(Merge(left, right, height, size))
        joined = next_node
        next_node += 1
        # Lance-Williams, average linkage: the new cluster's distance to
        # everything else is the sizes-weighted mean of its two halves'.
        for other in list(live):
            if other in (left, right):
                continue
            mixed = ((live[left] * gap(left, other)
                      + live[right] * gap(right, other)) / size)
            if mixed < FARTHEST:
                between[(joined, other) if joined < other
                        else (other, joined)] = mixed
        for node in (left, right):
            del live[node]
            for other in list(live) + [joined]:
                between.pop((node, other) if node < other else (other, node),
                            None)
        live[joined] = size
    return _in_height_order(count, merges)


def _in_height_order(count: int, merges: List[Merge]) -> List[Merge]:
    """The same tree, with the joins in the order they happened by height.

    The chain algorithm finds a pair that any order of merging would have
    joined and joins it at once, which is what makes it fast - and means
    the joins come out in chain order rather than in height order. The
    tree is the same either way, but nothing downstream expects that: a
    dendrogram drawn in emitted order references a node it has not placed
    yet, and skips the branch without saying so.

    Average linkage is reducible, so the heights hold no inversions and
    sorting cannot invent one. The node numbers are rewritten to match,
    because a merge's number is its place in this list.
    """
    ordered = sorted(range(len(merges)),
                     key=lambda index: (merges[index].height, index))
    renumbered = {count + old: count + new
                  for new, old in enumerate(ordered)}

    def moved(node: int) -> int:
        return renumbered.get(node, node) if node >= count else node

    return [Merge(moved(merges[old].left), moved(merges[old].right),
                  merges[old].height, merges[old].size)
            for old in ordered]


def cut(count: int, merges: Sequence[Merge], height: float) -> List[List[int]]:
    """The flat grouping the tree gives at one height.

    Every merge below the height is kept; everything above it is left
    apart. This is what the old flat clustering produced, except that the
    height is now a knob on a picture rather than a threshold decided
    before anything was seen.
    """
    parent: Dict[int, int] = {}

    def root(node: int) -> int:
        while node in parent:
            node = parent[node]
        return node

    members: Dict[int, List[int]] = {index: [index] for index in range(count)}
    for index, merge in enumerate(merges):
        if merge.height > height:
            continue
        joined = count + index
        left, right = root(merge.left), root(merge.right)
        parent[left] = joined
        parent[right] = joined
        members[joined] = members.get(left, []) + members.get(right, [])
    groups = [sorted(members[root(index)]) for index in range(count)]
    seen: List[List[int]] = []
    for group in groups:
        if group not in seen:
            seen.append(group)
    return sorted(seen, key=lambda one: (-len(one), one[0]))


#: How far out of line a join has to be to count as a boundary.
#:
#: In standard deviations of the joins in the layer it heads. 1.15 is the
#: value scipy's own documentation uses for cutting a tree by
#: inconsistency, and it lands where it should here: a join at 0.45 over a
#: layer that joined at 0.10 scores above 2, where the steady assembly
#: inside one project scores 0.
#:
#: Lower splits more - every slight rise becomes a sub-task - and higher
#: gives one flat list again. It is a setting because the right value
#: depends on how varied the user's work is, and every task on the page
#: says its own score, so the number can be judged rather than guessed.
STANDS_OUT = 1.15

#: The smallest height difference that means anything, as a fraction of
#: the tallest join in this tree.
#:
#: It does two jobs, because they are the same judgement. Two joins closer
#: together than this are the same moment of the same assembly, so one
#: collapses into the other; and a join less than this above what it joins
#: is not a boundary however its score reads.
#:
#: A fraction rather than a distance, because the tree sets the scale. On
#: real states the joins climb in a smooth ramp - 0.07, 0.18, 0.25, 0.32,
#: 0.36, 0.37, 0.52, 0.61, 0.74, 0.81 - where a fixed five hundredths is
#: nothing at the top and everything at the bottom: it collapsed nothing,
#: so every layer was a pair and the whole calendar came out as one task.
#: A fifth of the tallest join reads that same tree as the four things it
#: is.
#:
#: The score needs the floor because it is a ratio, and a ratio explodes
#: where the spread underneath is near zero: two clumps joined at 0.13
#: whose own joins were at 0.10 and 0.11 score 1.34 on a gap of two
#: hundredths.
BARELY_TALLER = 0.2

#: How many sub-tasks one layer may show before the rest are gathered.
#:
#: Eight is about what a person reads as "a few". Above it the layer stops
#: being a summary of what is underneath and becomes the list it was meant
#: to replace.
ENOUGH_CHILDREN = 8


__all__ = ["Merge", "cluster", "cut",
           "FARTHEST", "STANDS_OUT", "BARELY_TALLER",
           "ENOUGH_CHILDREN"]
