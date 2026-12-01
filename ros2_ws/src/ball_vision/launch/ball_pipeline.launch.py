from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from ball_vision.parameters import DETECTOR_DEFAULTS, ParameterError, validate_detector
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def arg(name, value_type):
    return ParameterValue(LaunchConfiguration(name), value_type=value_type)


def validate_config(path):
    """Fail loudly when the detector would silently ignore or mistype overrides."""
    config = Path(path).expanduser()
    try:
        data = yaml.safe_load(config.read_text())
    except OSError as error:
        raise RuntimeError(f"cannot read config {config}: {error}") from error
    except yaml.YAMLError as error:
        raise RuntimeError(f"config {config} is not valid YAML: {error}") from error
    if data is None:
        return
    if not isinstance(data, dict):
        raise RuntimeError(f"config {config} must map node names to ros__parameters")
    if "detector" not in data:
        found = ", ".join(sorted(map(str, data))) or "none"
        raise RuntimeError(
            f"config {config} does not target node 'detector' (found: {found}); "
            "ROS 2 silently ignores sections whose node name does not match"
        )
    section = data["detector"]
    if not isinstance(section, dict) or not isinstance(section.get("ros__parameters"), dict):
        raise RuntimeError(
            f"config {config}: detector section needs a ros__parameters mapping"
        )
    supplied = {
        name: value
        for name, value in section["ros__parameters"].items()
        if name in DETECTOR_DEFAULTS
    }
    try:
        validate_detector(supplied)
    except ParameterError as error:
        raise RuntimeError(f"config {config}: {error}") from error


def generate_launch_description():
    default_config = str(Path(get_package_share_directory("ball_vision")) / "config/debug.yaml")
    args = {
        "video": "", "config": default_config,
        "use_video_source": "true", "use_live_age": "auto",
        "paused": "false", "loop": "true", "fps": "30.0", "trace_dir": "",
        "publish_images": "true",
        "subscription_depth": "1", "pending_policy": "inline", "simulated_delay_ms": "0",
        "valid_age_ms": "100.0", "snapshot_input": "false",
        "snapshot_dir": "runs/snapshots", "review": "false",
    }

    def launch_nodes(context):
        validate_config(LaunchConfiguration("config").perform(context))
        source_enabled = ParameterValue(
            LaunchConfiguration("use_video_source"), value_type=bool
        ).evaluate(context)
        live_setting = LaunchConfiguration("use_live_age").perform(context).strip().lower()
        if live_setting in ("", "auto"):
            live_age = source_enabled
        elif live_setting in ("true", "1"):
            live_age = True
        elif live_setting in ("false", "0"):
            live_age = False
        else:
            raise RuntimeError("use_live_age must be auto, true, or false")
        trace_dir = arg("trace_dir", str)
        nodes = []
        if source_enabled:
            nodes.append(
                Node(package="ball_vision", executable="video_source", output="screen",
                     parameters=[{"video": arg("video", str), "fps": arg("fps", float),
                                  "paused": arg("paused", bool), "loop": arg("loop", bool),
                                  "publish_images": arg("publish_images", bool),
                                  "trace_dir": trace_dir}])
            )
        nodes.extend([
            Node(package="ball_vision", executable="detector", output="screen",
                 parameters=[LaunchConfiguration("config"), {
                     "subscription_depth": arg("subscription_depth", int),
                     "pending_policy": arg("pending_policy", str),
                     "simulated_delay_ms": arg("simulated_delay_ms", int),
                     "trace_dir": trace_dir,
                 }]),
            Node(package="ball_vision", executable="preview", output="screen",
                 parameters=[{"valid_age_ms": arg("valid_age_ms", float),
                              "use_live_age": live_age,
                              "trace_dir": trace_dir,
                              "snapshot_input": arg("snapshot_input", bool),
                              "snapshot_dir": arg("snapshot_dir", str)}]),
            Node(package="ball_vision", executable="review", output="screen",
                 condition=IfCondition(LaunchConfiguration("review"))),
        ])
        return nodes

    return LaunchDescription([
        *[DeclareLaunchArgument(key, default_value=value) for key, value in args.items()],
        OpaqueFunction(function=launch_nodes),
    ])
