"""Replay one recorded session, re-detect every source image, and compare results.

The source node is disabled, only /camera/image_raw is played back, and the new
/ball/detection stream is recorded into its own bag so it never mixes with the
original detections. Requires a sourced ROS 2 workspace.

Example:
    python3 ros2_ws/scripts/replay_check.py runs/session runs/replay_check
"""

import argparse
import time
from pathlib import Path

from benchmark import run_logged, wait_for
from compare_replay import (
    RESULT_TOPIC,
    bag_summary,
    compare,
    format_report,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="session bag with images and results")
    parser.add_argument("output", type=Path, help="new directory for replay artifacts")
    parser.add_argument("--config", type=Path, help="detector config used for re-detection")
    parser.add_argument("--rate", type=float, default=1.0, help="bag playback rate")
    parser.add_argument("--timeout", type=float, default=120.0, help="playback timeout in seconds")
    parser.add_argument(
        "--settle-seconds", type=float, default=1.5,
        help="wait after playback for the detector to finish queued images",
    )
    args = parser.parse_args()
    if args.rate <= 0:
        parser.error("--rate must be positive")
    original = args.original.resolve(strict=True)
    output = args.output.resolve()
    try:
        output.mkdir(parents=True)
    except FileExistsError:
        parser.error(f"output directory already exists: {output}")
    if args.config is not None and not args.config.is_file():
        parser.error(f"config file not found: {args.config}")

    summary = bag_summary(original)
    for topic in ("/camera/image_raw", RESULT_TOPIC):
        if topic not in summary["topics"]:
            raise SystemExit(f"Original bag has no {topic} topic: {original}")

    launch_command = [
        "ros2", "launch", "ball_vision", "ball_pipeline.launch.py",
        "use_video_source:=false", "use_live_age:=false",
        f"trace_dir:={output / 'trace'}",
    ]
    if args.config is not None:
        launch_command.append(f"config:={args.config.resolve(strict=True)}")
    replay_bag = output / "replay_detections"
    record_command = [
        "ros2", "bag", "record", "-s", "mcap", "-o", str(replay_bag), RESULT_TOPIC,
    ]
    play_command = [
        "ros2", "bag", "play", str(original),
        "--topics", "/camera/image_raw", "--rate", str(args.rate),
    ]

    launch_log = output / "launch.log"
    record_log = output / "record.log"
    play_log = output / "play.log"
    with run_logged(launch_command, launch_log) as launch:
        wait_for("Preview mode=replay", launch_log, launch, timeout=30)
        wait_for("subscription_depth=", launch_log, launch, timeout=30)
        with run_logged(record_command, record_log) as record:
            wait_for(f"Subscribed to topic '{RESULT_TOPIC}'", record_log, record, timeout=30)
            # Let both publishers and subscribers finish discovery before playback.
            time.sleep(0.5)
            with run_logged(play_command, play_log) as play:
                play.wait(timeout=args.timeout)
                if play.returncode != 0:
                    raise RuntimeError(f"Bag playback failed; inspect {play_log}")
            time.sleep(args.settle_seconds)
        if not (replay_bag / "metadata.yaml").is_file():
            raise RuntimeError(f"Replay bag was not finalized; inspect {record_log}")

    result = compare(original, replay_bag)
    report = format_report(result)
    report_path = output / "report.txt"
    report_path.write_text(report + "\n")
    print(report)
    print(f"Replay bag: {replay_bag}")
    print(f"Report: {report_path}")
    print(f"Logs: {launch_log}, {record_log}, {play_log}")


if __name__ == "__main__":
    main()
