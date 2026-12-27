"""Test mesh topology and localization independently of the FLAC3D console."""
import pytest

from flac3d_workflow.fields import parse_fields, screen, surfaces
from flac3d_workflow.viz.fields import category


def test_face_adjacency_and_exposed_surface():
    cells = {1: (.1, 1, (1, 2, 3, 4, 5, 6, 7, 8)),
             2: (.2, 4, (2, 9, 5, 7, 10, 8, 11, 12)),
             3: (.2, 1, (12, 13, 14, 15, 16, 17, 18, 19))}
    shell, neighbors = surfaces(cells)
    assert len(shell) == 16
    assert neighbors == {1: {2}, 2: {1}, 3: set()}
    assert screen(cells, neighbors, 85)[1] == set()
    cells[1] = (.2, 1, cells[1][2])
    assert screen(cells, neighbors, 85)[1] == {1, 2}
    cells[2] = (.2, 2, cells[2][2])
    assert not screen(cells, neighbors, 85)[1]


def test_zero_field_and_threshold():
    zones = {1: (0, 5, ()), 2: (0, 5, ())}
    assert screen(zones, {1: {2}, 2: {1}}, 85) == (0, set())
    with pytest.raises(ValueError):
        screen(zones, {}, 100)


def test_flags():
    assert [category(i) for i in (0, 4, 8, 12, 5, 10, 15)] == [0, 1, 1, 1, 2, 3, 4]


def test_partial_export():
    log = ("factor=2.0\nnodes=8\nzones=1\n" +
           "".join(f"P,{i},1,2,3,0,0,0\n" for i in range(1, 9)) +
           "Z,1,0.02,1,1,2,3,4,5,6,7,8\nflac3d>program quit\n")
    assert len(parse_fields(log, 1, 2.0)[0]) == 8
    for invalid in [log[:-10], log.replace("factor=2", "factor=3"),
                    log.replace("7,8", "7,9"), log.replace("0.02", "nan")]:
        with pytest.raises(ValueError):
            parse_fields(invalid, 1, 2.0)
