"""Latency budget: prompt received -> first text token sent, rules brain, in process."""
import json
import statistics
import time

from tests.conftest import prompt, setup_msg

UTTERANCES = ["fifty-two got twenty mils of pen and strep, no, thirty", "no, forty", "yes",
              "forty-four calved a heifer calf angus", "yes", "what's on withdrawal", "is 47 clear to sell",
              "what's due this week", "say that again", "scratch that"]


async def test_turn_latency_budget(make_relay, wire):
    relay = make_relay()
    await relay.on_message(json.dumps(setup_msg()))
    samples = []
    for _ in range(3):
        for u in UTTERANCES:
            n = len(wire.out)
            t0 = time.perf_counter()
            await relay.on_message(json.dumps(prompt(u)))
            assert len(wire.out) > n
            samples.append((time.perf_counter() - t0) * 1000)
    relay._disarm_silence()
    p50 = statistics.median(samples)
    p95 = sorted(samples)[int(0.95 * len(samples)) - 1]
    print(f"rules-brain turn latency p50={p50:.1f}ms p95={p95:.1f}ms n={len(samples)}")
    assert p50 < 150 and p95 < 400
