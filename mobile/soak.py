#!/usr/bin/env python3
"""Sample verified reads on a phone or through a loopback SSH tunnel.

Each check includes readiness, chain ID, block number, balance and decimals.
Availability is the fraction of successful samples, never continuous uptime.
"""
import argparse
import contextlib
import http.client
import io
import json
import math
import sys
import time
import uuid

import probe
import continuity


def check(host, counts=None):
    """Keep the one-shot probe's raw output and exception text out of logs."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            probe.check(host, counts)
    except TimeoutError:
        return "timeout"
    except (OSError, http.client.HTTPException):
        return "transport"
    except RuntimeError as exc:
        if str(exc).startswith("Waiting for "):
            return "not_ready"
        if str(exc).startswith("Expected PulseChain"):
            return "wrong_chain_or_source"
        return "rpc_error"
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
        return "invalid_response"
    return None


def sample(host, count, interval, *, log=None, screen_off=False):
    run = uuid.uuid4().hex

    def record(kind, **fields):
        if log is not None:
            print(json.dumps({"run": run, "type": kind, **fields}, allow_nan=False),
                  file=log, flush=True)

    clock = continuity.ResumeWatch()
    origin, offset = continuity.clocks()
    clock.update(origin,offset)
    previous_uptime = None
    gaps = restarts = 0
    startup = completed = interruptions = streak = longest = skipped = 0
    first_s = None
    successes = []
    try:
        for i in range(count):
            if i:
                # Schedule from the last actual start. Skip missed slots instead
                # of launching concurrent reads or a burst after device sleep.
                elapsed = continuity.clocks()[0] - started
                slots = int(elapsed // interval) + 1
                time.sleep(max(1, slots * interval - elapsed))
                skipped += max(slots, int((continuity.clocks()[0] - started) // interval)) - 1
            started, offset = continuity.clocks()
            gap, suspend = clock.update(started, offset)
            utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            counts = {}
            error = check(host, counts)
            end, finish_offset = continuity.clocks()
            if offset is not None and finish_offset is not None:
                suspend += max(0,finish_offset-offset)
            # The next sample must not double count a pause inside this read.
            clock.offset = finish_offset
            late = gap > interval + 3 or suspend >= 3 or end-started > interval
            uptime = counts.get("uptimeSec")
            reset = previous_uptime is not None and uptime is not None and uptime < previous_uptime
            if uptime is not None:
                previous_uptime = uptime
            gaps += int(late)
            restarts += int(reset)
            latency = round((end - started) * 1000, 2)
            completed += 1
            if error is None:
                if first_s is None:
                    first_s = round(end - origin, 3)
                successes.append(latency)
                streak = 0
                phase = "verified"
            elif first_s is None:
                startup += 1
                phase = "startup"
            else:
                if streak == 0:
                    interruptions += 1
                streak += 1
                longest = max(streak, longest)
                phase = "interruption"
            record("sample", number=completed, started_utc=utc, phase=phase,
                   error=error, elapsed_s=round(end - origin, 3), latency_ms=latency,
                   skipped_slots=skipped, peer_counters=counts, unobserved_gap=late,
                   suspend_s=round(suspend,2) if finish_offset is not None else None, restart=reset)
            outcome = "PASS" if error is None else f"NOT READY ({phase}, {error})"
            print(f"{utc} {completed}/{count} {outcome} {latency:.2f} ms | "
                  f"Verified reads {len(successes)}/{completed} | startup failures {startup} | "
                  f"interruptions {interruptions} | current failed service samples {streak}",
                  flush=True)
    finally:
        # Also report the completed samples on Ctrl+C; a pending probe is unobserved.
        n = len(successes)
        service = completed - startup
        rate = round(100 * n / service, 3) if service else None
        elapsed_s = round(continuity.clocks()[0] - origin, 3)
        mean = round(sum(successes) / n, 2) if n else None
        p95 = sorted(successes)[math.ceil(.95 * n) - 1] if n else None
        peak = max(successes, default=None)
        record("summary", requested=count, interval_s=interval, completed=completed,
               elapsed_s=elapsed_s, skipped_slots=skipped, startup_failures=startup,
               first_verified_s=first_s, verified=n, service_samples=service,
               service_verified_pct=rate, interruptions=interruptions,
               longest_failed_service_samples=longest, interruption_open=bool(streak),
               verified_mean_ms=mean, verified_p95_ms=p95, verified_max_ms=peak,
               screen_off_test=screen_off, gaps=gaps, detected_restarts=restarts)
        print(f"Summary: {completed}/{count} samples in {elapsed_s}s | skipped slots {skipped} | "
              f"startup failures {startup} | verified {n}/{completed}", flush=True)
        if n:
            print(f"First verified read after {first_s}s | from first success {n}/{service} ({rate}%) | "
                  f"interruptions {interruptions} | longest run of failed service samples {longest} | "
                  f"interruption open {bool(streak)}\n"
                  f"Verified check latency (ms): mean {mean}, p95 {p95}, max {peak}", flush=True)
        else:
            print("No verified reads. Post-startup availability and latency unavailable.", flush=True)
        if screen_off:
            print(f"Screen-off test | gaps {gaps} | detected restarts {restarts} | skipped {skipped}")
    return len(successes) == count and not (screen_off and (gaps or restarts or skipped))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ssh", action="store_true", help="use 127.0.0.1 instead of the phone's 127.0.0.2")
    cli.add_argument("--screen-off", action="store_true", help="fail on gaps and observed restarts too. Lock the phone manually after the first sample.")
    cli.add_argument("--count", type=int, default=60, help="number of samples, default 60")
    cli.add_argument("--interval", type=int, default=60, help="seconds between sample starts, minimum 15")
    cli.add_argument("--jsonl", metavar="PATH", help="append sample and summary records, one run ID per invocation")
    args = cli.parse_args(argv)
    if args.screen_off and args.count < 2:
        cli.error("Screen-off testing requires at least two samples")
    if not 1 <= args.count <= 10080 or not 15 <= args.interval <= 86400:
        cli.error("Use 1 to 10080 samples and an interval of 15 to 86400 seconds")
    try:
        with (open(args.jsonl, "a", encoding="utf-8") if args.jsonl else contextlib.nullcontext()) as log:
            ok = sample("127.0.0.1" if args.ssh else "127.0.0.2", args.count, args.interval, log=log, screen_off=args.screen_off)
    except OSError:
        print("Monitor I/O failed. Check log permissions and free space.", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
