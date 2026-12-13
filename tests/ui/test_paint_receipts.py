"""Only a post-commit synchronization can acknowledge that input's frame."""

from tests.ui.paint_receipts import PaintReceipts


def test_an_older_inflight_frame_cannot_acknowledge_a_new_input():
    receipts = PaintReceipts()
    receipts.synchronized()
    generation = receipts.commit()
    receipts.swapped()
    assert not receipts.complete(generation)
    receipts.synchronized()
    assert not receipts.complete(generation)
    receipts.swapped()
    assert receipts.complete(generation)


def test_each_input_requires_its_own_committed_synchronized_swapped_sequence():
    receipts = PaintReceipts()
    first = receipts.commit()
    receipts.synchronized()
    receipts.swapped()
    second = receipts.commit()
    assert receipts.complete(first) and not receipts.complete(second)
    receipts.swapped()
    assert not receipts.complete(second)
    receipts.synchronized()
    receipts.swapped()
    assert receipts.complete(second)
