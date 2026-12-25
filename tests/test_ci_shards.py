"""The CI parts together run every test file once."""
import pytest

from tests.conftest import shard_of


@pytest.mark.parametrize('parts', [1, 2, 3])
def test_parts_cover_every_file_once(parts):
    files = [f'test_{n:03}.py' for n in range(157)]
    chosen = [shard_of(files, f'{part}/{parts}') for part in range(1, parts + 1)]
    assert sorted(name for part in chosen for name in part) == files


@pytest.mark.parametrize('spec', ['0/2', '3/2', '1', '1/0', 'a/b', '-1/2'])
def test_invalid_part_is_refused(spec):
    with pytest.raises(ValueError):
        shard_of(['test_a.py'], spec)
