"""Use a headless renderer for numerical and Streamlit workflow tests."""
import matplotlib
import pytest

matplotlib.use('Agg')


def shard_of(paths, spec):
    """Return the test files of part I of N. Every file belongs to exactly one part."""
    part, _, parts = spec.partition('/')
    if not (part.isdecimal() and parts.isdecimal() and 1 <= int(part) <= int(parts)):
        raise ValueError(f'--shard must be I/N with 1 <= I <= N, not {spec!r}')
    return set(sorted(set(paths))[int(part) - 1::int(parts)])


def pytest_addoption(parser):
    parser.addoption('--shard', metavar='I/N', help='run only part I of N, split by test file')


def pytest_collection_modifyitems(config, items):
    spec = config.getoption('--shard')
    if not spec:
        return
    try:
        chosen = shard_of([item.path.name for item in items], spec)
    except ValueError as error:
        raise pytest.UsageError(str(error)) from error
    config.hook.pytest_deselected(items=[item for item in items if item.path.name not in chosen])
    items[:] = [item for item in items if item.path.name in chosen]
