"""Release-only test gating: skip, with the reason, tests whose inputs are not published yet.

The held-out opening books are published only after the final held-out evaluation, and the
model-provider adapters (raw LLM play, the authoring round loop) are not part of this release.
"""

import importlib.util
from pathlib import Path

import pytest

BOOKS = Path(__file__).resolve().parent / "books"
NEEDS = {
    "test_books_are_disjoint_and_parse": ("book", "eval.epd"),
    "test_queue_confirmation_plays_the_reserved_book_and_hides_the_games": ("book", "final.epd"),
    "test_head_to_head_stops_unscored_when_the_transport_is_blocked_and_resumes": ("module", "transport.raw_play"),
    "test_raw_spec_passes_the_reasoning_effort": ("module", "transport.raw_play"),
    "test_each_evaluation_list_keeps_its_own_best": ("module", "transport.open_rounds"),
}


def pytest_collection_modifyitems(config, items):
    for item in items:
        kind, name = NEEDS.get(item.name, (None, None))
        if kind == "book" and not (BOOKS / name).exists():
            item.add_marker(pytest.mark.skip(reason=f"held-out book {name} is published after the final evaluation"))
        if kind == "module" and importlib.util.find_spec(name) is None:
            item.add_marker(pytest.mark.skip(reason=f"{name} (model-provider adapter) is not part of this release"))
