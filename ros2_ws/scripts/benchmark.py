"""Run a fixed 30 FPS benchmark with configurable simulated processing delay."""
import argparse
import csv
import math
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import rosbag2_py
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import Image


@contextmanager
def run_logged(command, path):
    # Some background shells pass SIG_IGN for SIGINT to their children.
    # Restore the default before the ROS CLI installs its own shutdown handler.
    wrapper = (
        "import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); "
        "os.execvp(sys.argv[1], sys.argv[1:])"
    )
    with path.open("w") as output:
        process = subprocess.Popen(
            [sys.executable, "-c", wrapper, *command], stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
        )
        try:
            yield process
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def wait_for(text, path, process, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if text in path.read_text(errors="replace"):
            return
        if process.poll() is not None:
            break
        time.sleep(0.2)
    raise RuntimeError(f"Expected {text!r} in {path}")


def rows(path):
    with path.open() as source:
        return list(csv.DictReader(source))


def saved_raw_stamps(bag):
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag), storage_id="mcap"),
                rosbag2_py.ConverterOptions("", ""))
    reader.set_filter(rosbag2_py.StorageFilter(topics=["/camera/image_raw"]))
    stamps = set()
    while reader.has_next():
        _, data, _ = reader.read_next()
        stamp = deserialize_message(data, Image).header.stamp
        stamps.add(stamp.sec * 1_000_000_000 + stamp.nanosec)
    return stamps


def p95(values):
    ordered = sorted(values)
    return round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2)


def summarize(directory, valid_age_ms):
    frames = {int(row["stamp_ns"]): row["frame"] for row in rows(directory / "source.csv")}
    source = set(frames)
    detector = rows(directory / "detector.csv")
    preview = rows(directory / "preview.csv")
    ages = [float(row["age_ms"]) for row in preview]
    if not source or not ages:
        raise RuntimeError(f"No source frames or no preview results. Inspect {directory / 'launch.log'}.")
    waits = [(int(row["start_ns"]) - int(row["enqueue_ns"])) / 1e6 for row in detector]
    processed = {int(row["stamp_ns"]) for row in detector}
    bag = directory / "bag"
    if not (bag / "metadata.yaml").is_file():
        raise RuntimeError(f"Recording was not finalized, inspect {directory / 'record.log'}.")
    saved = saved_raw_stamps(bag)
    missing = source - saved
    with (directory / "missing_raw.csv").open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["frame", "stamp_ns"])
        writer.writerows((frames[stamp], stamp) for stamp in sorted(missing))
    valid = sum(age <= valid_age_ms for age in ages)
    return {
        "published": len(source), "processed": len(source & processed),
        "skipped": len(source - processed), "received": len(preview),
        "valid_age_ms": valid_age_ms, "valid_results": valid,
        "over_valid_age": len(ages) - valid, "age_avg_ms": round(sum(ages) / len(ages), 2),
        "age_max_ms": round(max(ages), 2), "age_p95_ms": p95(ages),
        "app_wait_p95_ms": p95(waits) if waits else "",
        "raw_recorded": len(source & saved), "raw_missing": len(missing),
    }


def unpause():
    command = ["ros2", "param", "set", "--no-daemon", "--spin-time", "2",
               "/video_source", "paused", "false"]
    for _ in range(3):
        answer = subprocess.run(command, text=True, capture_output=True, timeout=12)
        if answer.returncode == 0 and "Set parameter successful" in answer.stdout:
            return
    raise RuntimeError(answer.stderr or answer.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--policy", choices=("inline", "fifo", "latest"), default="inline")
    parser.add_argument("--delay-ms", type=int, default=50)
    parser.add_argument("--valid-age-ms", type=float, default=100.0)
    args = parser.parse_args()
    if not math.isfinite(args.valid_age_ms) or args.valid_age_ms <= 0:
        parser.error("--valid-age-ms must be finite and positive")
    if args.delay_ms < 0:
        parser.error("--delay-ms must be non-negative")
    video, directory = args.video.resolve(strict=True), args.output.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    launch_log = directory / "launch.log"
    record_log = directory / "record.log"
    with run_logged([
        "ros2", "launch", "ball_vision", "ball_pipeline.launch.py",
        f"video:={video}", "paused:=true", "loop:=false", "fps:=30.0",
        f"simulated_delay_ms:={args.delay_ms}", f"trace_dir:={directory}",
        "subscription_depth:=1", f"pending_policy:={args.policy}",
        f"valid_age_ms:={args.valid_age_ms}",
    ], launch_log) as launch:
        wait_for("Source started", launch_log, launch)
        wait_for(f"pending_policy={args.policy}", launch_log, launch)
        wait_for("STATS", launch_log, launch)
        with run_logged([
            "ros2", "bag", "record", "-s", "mcap", "-o", str(directory / "bag"),
            "/camera/image_raw", "/ball/detection",
        ], record_log) as record:
            wait_for("Subscribed to topic '/camera/image_raw'", record_log, record)
            wait_for("Subscribed to topic '/ball/detection'", record_log, record)
            unpause()
            wait_for("END_OF_INPUT", launch_log, launch)
            time.sleep(1.2)
    result = {
        "video": video.name,
        "policy": args.policy,
        "delay_ms": args.delay_ms,
        "pending_depth": {"inline": 0, "fifo": 10, "latest": 1}[args.policy],
        **summarize(directory, args.valid_age_ms),
    }
    with (directory / "summary.csv").open("w", newline="") as summary:
        writer = csv.DictWriter(summary, fieldnames=list(result))
        writer.writeheader()
        writer.writerow(result)
    print(result)


if __name__ == "__main__":
    main()
