"""Issue #32: straight-line distances between teams."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.distances import distance_km, distance_matrix

OLD_CAMPUS = (41.3163, -72.9223)
EAST_ROCK = (41.3270, -72.9080)


def team(pk, latitude=None, longitude=None):
    return SimpleNamespace(pk=pk, latitude=latitude, longitude=longitude)


class DistanceKmTests(SimpleTestCase):
    def test_same_point_is_zero(self):
        self.assertEqual(distance_km(OLD_CAMPUS, OLD_CAMPUS), 0)

    def test_one_degree_of_latitude(self):
        self.assertAlmostEqual(distance_km((41, -72), (42, -72)), 111.2, delta=0.1)

    def test_old_campus_to_east_rock(self):
        self.assertAlmostEqual(distance_km(OLD_CAMPUS, EAST_ROCK), 1.67, delta=0.05)

    def test_symmetric(self):
        self.assertEqual(distance_km(OLD_CAMPUS, EAST_ROCK), distance_km(EAST_ROCK, OLD_CAMPUS))


class DistanceMatrixTests(SimpleTestCase):
    def test_every_ordered_pair_of_different_teams(self):
        teams = [team(1, *OLD_CAMPUS), team(2, *EAST_ROCK), team(3, 41.31, -72.93)]
        matrix = distance_matrix(teams)
        expected = {(a, b) for a in (1, 2, 3) for b in (1, 2, 3) if a != b}
        self.assertEqual(set(matrix), expected)
        for i in (1, 2, 3):
            self.assertNotIn((i, i), matrix)
        self.assertAlmostEqual(matrix[(1, 2)], 1.67, delta=0.05)
        self.assertEqual(matrix[(1, 2)], matrix[(2, 1)])

    def test_missing_coordinates_give_none(self):
        teams = [team(1, *OLD_CAMPUS), team(2), team(3, *EAST_ROCK), team(4, 41.3, None)]
        matrix = distance_matrix(teams)
        for other in (1, 3, 4):
            self.assertIsNone(matrix[(2, other)])
            self.assertIsNone(matrix[(other, 2)])
        self.assertIsNone(matrix[(1, 4)])
        self.assertIsNotNone(matrix[(1, 3)])

    def test_empty(self):
        self.assertEqual(distance_matrix([]), {})
