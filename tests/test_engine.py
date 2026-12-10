from datetime import timedelta

from helpers import at, bar

from treeframe.config import Config
from treeframe.engine import Engine
from treeframe.models import Setup, Side


class FiresOnce:
    """A stand-in strategy that signals on the candle that opens at minute 5."""

    def on_bar(self, b):
        return Setup(Side.LONG, b.close, "test") if b.ts == at(5) else None

    def reset(self):
        pass


def test_exact_timing_from_signal_to_fill():
    """Minute-5 candle closes at 6:00 -> alert at 6:00 -> fill at the open of minute 7."""
    e = Engine([FiresOnce()], Config())
    fired = [a for i in range(7) if (a := e.on_bar(bar(i, 5000)))]
    assert [a.created_at for a in fired] == [at(6)]
    assert fired[0].expires_at == at(6) + timedelta(minutes=3)
    assert e.sim.position is None
    e.on_bar(bar(7, 5001))
    assert e.sim.position.entry_ts == at(7)
    assert e.sim.position.entry == 5001.25


def test_contract_roll_resets_strategies():
    s, resets = FiresOnce(), []
    s.reset = lambda: resets.append(1)
    e = Engine([s], Config())
    e.on_bar(bar(0, 5000, contract="H"))
    e.on_bar(bar(1, 5000, contract="H"))
    e.on_bar(bar(2, 5060, contract="M"))
    assert len(resets) == 2
