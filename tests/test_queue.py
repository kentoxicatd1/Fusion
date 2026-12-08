from random import Random

import pytest

from fusion.core.queue import PlaybackQueue


def test_ordered_queue_navigation_and_repeat_modes() -> None:
    queue = PlaybackQueue()
    assert queue.next() is None
    assert queue.previous() is None
    assert queue.peek_next() is None
    assert queue.peek_previous() is None
    queue.append("one")
    assert queue.peek_next() == "one"
    assert queue.next() == "one"
    assert queue.index == 0
    assert queue.replace(["one", "two", "three"], start=1) == "two"
    assert queue.peek_previous() == "one"
    assert queue.previous() == "one"
    assert queue.peek_previous() is None
    assert queue.previous() is None
    queue.repeat = "one"
    assert queue.peek_next(automatic=True) == "one"
    assert queue.next(automatic=True) == "one"
    assert queue.next() == "two"
    assert queue.next() == "three"
    assert queue.next() is None
    assert queue.peek_next() is None
    queue.repeat = "all"
    assert queue.peek_next() == "one"
    assert queue.next() == "one"
    assert queue.peek_previous() == "three"
    assert queue.previous() == "three"


def test_drag_and_drop_reorders_duplicate_paths_without_losing_current_identity() -> None:
    queue = PlaybackQueue()
    queue.replace(["one", "two", "one", "three"], start=2)
    queue.move(0, 3)
    assert queue.items == ("two", "one", "three", "one")
    assert queue.current == "one"
    assert queue.index == 1
    assert queue.remove(3) == "one"
    assert queue.index == 1
    assert queue.remove(1) == "one"
    assert queue.current == "three"
    assert queue.index == 1
    assert queue.remove(1) == "three"
    assert queue.current == "two"
    assert queue.remove(0) == "two"
    assert queue.current is None
    with pytest.raises(IndexError):
        queue.jump(-1)
    with pytest.raises(IndexError):
        queue.replace(["test"], start=1)


def test_shuffle_covers_every_track_and_supports_backward_navigation() -> None:
    queue = PlaybackQueue(Random(1))
    queue.shuffle = True
    queue.replace(["a", "b", "c", "d"])
    preview = queue.peek_next()
    first = queue.next()
    assert preview == first
    assert queue.peek_previous() == "a"
    assert queue.previous() == "a"
    assert queue.next() == first
    queue.append("e")
    assert {"a", first, queue.next(), queue.next(), queue.next()} == {"a", "b", "c", "d", "e"}
    assert queue.next() is None
    queue.repeat = "all"
    last = queue.current
    preview = queue.peek_next()
    assert queue.next() == preview
    assert queue.current != last
    assert queue.previous() == last
    queue.jump(2)
    queue.shuffle = False
    assert queue.current == "c"
    assert queue.next() == "d"
