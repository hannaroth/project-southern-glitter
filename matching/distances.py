"""Straight-line distances between teams (#32, contract 5.3 of docs/sprint-3-plan.md)."""

import math

EARTH_RADIUS_KM = 6371.0088


def distance_km(a, b):
    """Great-circle (haversine) distance in km between two (latitude, longitude) pairs."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def _coordinates(team):
    if team.latitude is None or team.longitude is None:
        return None
    return team.latitude, team.longitude


def distance_matrix(teams):
    """{(id_a, id_b): km} for every ordered pair of different teams; None if either lacks coordinates."""
    teams = list(teams)
    points = {team.pk: _coordinates(team) for team in teams}
    matrix = {}
    for a in points:
        for b in points:
            if a == b:
                continue
            if points[a] is None or points[b] is None:
                matrix[(a, b)] = None
            else:
                matrix[(a, b)] = distance_km(points[a], points[b])
    return matrix
