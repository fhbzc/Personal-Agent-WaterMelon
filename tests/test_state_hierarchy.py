"""A tree rather than a list of groups.

A flat grouping has to choose an altitude before it has seen anything -
which is what the similarity threshold was doing, quietly, for every group
at once. A fortnight on one paper is a handful of sittings on the scripts,
a few on the figures and two on the letter: one thing at one altitude and
three at another, and a list has to pick.

What is left of it is what the experience's patterns use (heartbeat/experience/patterns.py): `cluster` and `cut`.
(The tree read as layers, its leaves' order, the drawing for the panel and the cosine - layers, order, tree,
cosine - went with the old grouping, taken out 2026-11-22: nothing calls them.)
"""

import unittest

from personalized_agent.heartbeat.states.hierarchy import FARTHEST, cluster, cut


def apart(*pairs):
    """A distance map from (a, b, distance) triples."""
    return {(min(a, b), max(a, b)): d for a, b, d in pairs}


class JoiningTheNearestPairFirstTests(unittest.TestCase):

    #: Two tight clumps of three, one weak link between them.
    TWO_CLUMPS = apart((0, 1, 0.10), (0, 2, 0.12), (1, 2, 0.11),
                       (3, 4, 0.15), (3, 5, 0.14), (4, 5, 0.16),
                       (2, 3, 0.80))

    def test_nothing_to_join(self) -> None:
        self.assertEqual(cluster(0, {}), [])
        self.assertEqual(cluster(1, {}), [])

    def test_two_states_make_one_merge(self) -> None:
        merges = cluster(2, apart((0, 1, 0.3)))
        self.assertEqual(len(merges), 1)
        self.assertAlmostEqual(merges[0].height, 0.3)
        self.assertEqual(merges[0].size, 2)

    def test_everything_ends_up_in_one_tree(self) -> None:
        """Even the parts with nothing between them. A state that joins
        nothing is a finding about that state; a state left out of the
        tree is a state the picture does not mention."""
        merges = cluster(6, self.TWO_CLUMPS)
        self.assertEqual(len(merges), 5)
        self.assertEqual(merges[-1].size, 6)

    def test_the_closest_pairs_are_joined_first(self) -> None:
        """And come back in that order.

        The chain algorithm joins a pair the moment it finds one that any
        order of merging would have joined, which is what makes it fast
        and means the joins arrive in chain order. Nothing downstream
        expects that: a dendrogram drawn in that order references a node
        it has not placed yet and drops the branch without saying so.
        """
        merges = cluster(6, self.TWO_CLUMPS)
        heights = [merge.height for merge in merges]
        self.assertEqual(heights, sorted(heights),
                         "a later merge was closer than an earlier one")

    def test_and_every_join_names_children_that_already_exist(self) -> None:
        merges = cluster(6, self.TWO_CLUMPS)
        for index, merge in enumerate(merges):
            for child in (merge.left, merge.right):
                self.assertLess(child, 6 + index,
                                "a join names a node made after it")

    def test_a_merge_is_a_node_the_next_merge_can_use(self) -> None:
        """Node numbers below the leaf count are states; from there up
        they are the merges themselves, which is the shape everything that
        draws a dendrogram expects."""
        merges = cluster(6, self.TWO_CLUMPS)
        used = {merge.left for merge in merges} | {merge.right for merge in merges}
        self.assertTrue(any(node >= 6 for node in used))

    def test_the_same_states_give_the_same_tree(self) -> None:
        """A run that cannot be compared with the one before it cannot be
        read for what changed."""
        first = [(m.left, m.right, m.height) for m in cluster(6, self.TWO_CLUMPS)]
        again = [(m.left, m.right, m.height) for m in cluster(6, self.TWO_CLUMPS)]
        self.assertEqual(first, again)

    def test_unrelated_states_join_at_the_top(self) -> None:
        merges = cluster(4, apart((0, 1, 0.1), (2, 3, 0.1)))
        self.assertAlmostEqual(merges[-1].height, FARTHEST)

    def test_average_linkage_not_single(self) -> None:
        """Single linkage strings unrelated things together through one
        near-duplicate: a and b close, b and c far, joined at the distance
        of the closest pair. Average says what the two halves are actually
        like."""
        merges = cluster(3, apart((0, 1, 0.1), (1, 2, 0.9), (0, 2, 0.9)))
        self.assertGreater(merges[-1].height, 0.5)


class CuttingTheTreeTests(unittest.TestCase):
    """The flat grouping is one cut of the tree. The tree is every cut."""

    def setUp(self) -> None:
        self.merges = cluster(6, JoiningTheNearestPairFirstTests.TWO_CLUMPS)

    def test_a_cut_below_everything_leaves_singletons(self) -> None:
        self.assertEqual(len(cut(6, self.merges, 0.01)), 6)

    def test_a_cut_above_everything_leaves_one_group(self) -> None:
        self.assertEqual(cut(6, self.merges, 1.01), [[0, 1, 2, 3, 4, 5]])

    def test_a_cut_between_them_finds_the_two_clumps(self) -> None:
        self.assertEqual(cut(6, self.merges, 0.5), [[0, 1, 2], [3, 4, 5]])

    def test_the_biggest_group_comes_first(self) -> None:
        merges = cluster(5, apart((0, 1, 0.1), (1, 2, 0.1), (0, 2, 0.1),
                                  (3, 4, 0.1)))
        groups = cut(5, merges, 0.3)
        self.assertEqual(len(groups[0]), 3)


if __name__ == "__main__":
    unittest.main()
