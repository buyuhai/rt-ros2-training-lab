"""Compare original and recomputed Detection2DArray bags on shared frame stamps."""

import argparse
from pathlib import Path

import rosbag2_py
import yaml
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2DArray

RAW_TOPIC = "/camera/image_raw"
RESULT_TOPIC = "/ball/detection"


def stamp_ns(header):
    return header.stamp.sec * 1_000_000_000 + header.stamp.nanosec


def bag_summary(bag):
    metadata = Path(bag) / "metadata.yaml"
    if not metadata.is_file():
        raise RuntimeError(f"Bag metadata not found: {metadata}")
    info = yaml.safe_load(metadata.read_text())["rosbag2_bagfile_information"]
    topics = {}
    for entry in info["topics_with_message_count"]:
        topic = entry["topic_metadata"]
        topics[topic["name"]] = {"type": topic["type"], "count": entry["message_count"]}
    return {
        "messages": info["message_count"],
        "duration_s": info["duration"]["nanoseconds"] / 1e9,
        "topics": topics,
    }


def format_bag_summary(label, bag, summary):
    lines = [
        f"{label}: {bag}",
        f"  messages={summary['messages']} duration={summary['duration_s']:.3f}s",
    ]
    for name, topic in summary["topics"].items():
        lines.append(f"  {name}: {topic['count']} messages ({topic['type']})")
    return "\n".join(lines)


def _reader(bag):
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(bag), storage_id="mcap"),
        rosbag2_py.ConverterOptions("", ""),
    )
    return reader


def raw_stamps(bag):
    reader = _reader(bag)
    reader.set_filter(rosbag2_py.StorageFilter(topics=[RAW_TOPIC]))
    stamps = set()
    while reader.has_next():
        _, payload, _ = reader.read_next()
        stamps.add(stamp_ns(deserialize_message(payload, Image).header))
    return stamps


def detections(bag):
    reader = _reader(bag)
    reader.set_filter(rosbag2_py.StorageFilter(topics=[RESULT_TOPIC]))
    results = {}
    while reader.has_next():
        _, payload, _ = reader.read_next()
        message = deserialize_message(payload, Detection2DArray)
        results[stamp_ns(message.header)] = [
            (
                detection.bbox.center.position.x,
                detection.bbox.center.position.y,
                detection.bbox.size_x,
                detection.bbox.size_y,
            )
            for detection in message.detections
        ]
    return results


def compare(original, recomputed):
    original, recomputed = Path(original), Path(recomputed)
    raw = raw_stamps(original)
    before, after = detections(original), detections(recomputed)
    paired = before.keys() & after.keys() & raw
    missing = raw - after.keys()
    state_mismatches = sum(bool(before[stamp]) != bool(after[stamp]) for stamp in paired)
    count_mismatches = sum(len(before[stamp]) != len(after[stamp]) for stamp in paired)
    differences = [
        abs(old - new)
        for stamp in paired
        if len(before[stamp]) == len(after[stamp])
        for old_box, new_box in zip(before[stamp], after[stamp])
        for old, new in zip(old_box, new_box)
    ]
    return {
        "original": original,
        "recomputed": recomputed,
        "original_summary": bag_summary(original),
        "recomputed_summary": bag_summary(recomputed),
        "source_frames": len(raw),
        "original_results": len(before),
        "recomputed_results": len(after),
        "missing_results": sorted(missing),
        "results_without_source": sorted(after.keys() - raw),
        "paired_stamps": len(paired),
        "state_mismatches": state_mismatches,
        "count_mismatches": count_mismatches,
        "max_box_difference": max(differences, default=None),
    }


def format_report(result):
    maximum = result["max_box_difference"]
    lines = [
        format_bag_summary("Original bag", result["original"], result["original_summary"]),
        format_bag_summary(
            "Recomputed bag", result["recomputed"], result["recomputed_summary"]
        ),
        f"Source frames: {result['source_frames']}",
        f"Source frames without corresponding result: {len(result['missing_results'])}",
        f"Paired detection stamps: {result['paired_stamps']}",
        f"Total unpaired frame stamps: "
        f"{len(result['missing_results']) + len(result['results_without_source'])}",
        f"Empty/non-empty mismatches: {result['state_mismatches']}",
        f"Paired stamps with different detection counts: {result['count_mismatches']}",
        "Maximum paired box coordinate difference: "
        + (f"{maximum:.6f} px" if maximum is not None else "N/A"),
    ]
    if result["results_without_source"]:
        lines.append(
            f"Recomputed results without source frame: "
            f"{len(result['results_without_source'])}"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="bag recorded with raw images and results")
    parser.add_argument("recomputed", type=Path, help="bag containing only replayed results")
    args = parser.parse_args()
    print(format_report(compare(args.original, args.recomputed)))


if __name__ == "__main__":
    main()
