from pathlib import Path
from signal import SIG_IGN, SIGINT, signal
from time import monotonic_ns

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_srvs.srv import Trigger
from vision_msgs.msg import Detection2DArray

from .trace import Trace, image_qos, stamp_ns


class Preview(Node):
    def __init__(self):
        super().__init__("preview")
        self.max_age = self.declare_parameter("valid_age_ms", 100.0).value
        self.loss_ns = int(self.declare_parameter("stream_timeout_s", 0.5).value * 1e9)
        self.live = self.declare_parameter("use_live_age", True).value
        trace_dir = self.declare_parameter("trace_dir", "").value
        self.trace = Trace(
            trace_dir, "preview",
            ["stamp_ns", "receive_ns", "age_ms", "detections", "replay_delay_ms"],
        )
        self.received = 0
        self.valid = 0
        self.detected = 0
        self.age_sum = 0.0
        self.age_count = 0
        self.age_max = None
        self.window_received = 0
        self.window_valid = 0
        self.window_age_sum = 0.0
        self.window_age_count = 0
        self.window_age_max = None
        self.last_seen = None
        self.last_stamp = None
        self.replay_origin = None
        self.replay_delay = None
        self.state = "WAITING"
        self.bridge = CvBridge()
        self.snapshot_dir = Path(
            self.declare_parameter("snapshot_dir", "runs/snapshots").value
        ).expanduser()
        self.get_logger().info(
            f"Preview mode={'live' if self.live else 'replay'} "
            f"valid_age_ms={self.max_age:g} stream_timeout_s={self.loss_ns / 1e9:g}"
        )
        self.create_subscription(Detection2DArray, "/ball/detection", self.receive, 10)
        self.latest_debug_image = None
        self.snapshot_input = self.declare_parameter("snapshot_input", False).value
        if self.snapshot_input:
            self.create_subscription(Image, "/ball/debug_image", self.cache_image, image_qos(1))
        self.snapshot_service = self.create_service(
            Trigger, "/preview/save_snapshot", self.save_snapshot
        )
        self.create_timer(0.025, self.check_timeout)
        self.create_timer(1.0, self.report)

    def announce(self, state):
        if self.state != state:
            self.state = state
            self.get_logger().info(f"STATE {state}")

    def receive(self, msg):
        received_ns = self.get_clock().now().nanoseconds
        self.last_seen = monotonic_ns()
        self.last_stamp = stamp_ns(msg.header)
        age = (received_ns - self.last_stamp) / 1e6 if self.live else None
        if not self.live:
            if self.replay_origin is None:
                self.replay_origin = (self.last_stamp, received_ns)
            origin_stamp, origin_received = self.replay_origin
            self.replay_delay = max(
                0.0,
                ((received_ns - origin_received) - (self.last_stamp - origin_stamp)) / 1e6,
            )
        self.trace.write(
            self.last_stamp, received_ns, age, len(msg.detections), self.replay_delay
        )
        self.received += 1
        self.window_received += 1
        if age is not None:
            self.age_sum += age
            self.age_count += 1
            self.age_max = age if self.age_max is None else max(self.age_max, age)
            self.window_age_sum += age
            self.window_age_count += 1
            self.window_age_max = (
                age if self.window_age_max is None else max(self.window_age_max, age)
            )
        if age is not None and age > self.max_age:
            self.announce("STALE")
            return
        self.valid += 1
        self.window_valid += 1
        self.detected += int(bool(msg.detections))
        self.announce("DETECTED" if msg.detections else "NO_DETECTION")

    def check_timeout(self):
        if self.last_seen is None:
            return
        if monotonic_ns() - self.last_seen >= self.loss_ns:
            self.announce("STREAM_LOST")
        elif self.live and (self.get_clock().now().nanoseconds - self.last_stamp) / 1e6 > self.max_age:
            self.announce("STALE")

    def report(self):
        if self.live:
            age_avg = (
                f"{self.age_sum / self.age_count:.2f}" if self.age_count else "N/A"
            )
            age_max = f"{self.age_max:.2f}" if self.age_max is not None else "N/A"
            window_avg = (
                f"{self.window_age_sum / self.window_age_count:.2f}"
                if self.window_age_count else "N/A"
            )
            window_max = (
                f"{self.window_age_max:.2f}" if self.window_age_max is not None else "N/A"
            )
            self.get_logger().info(
                f"STATS received={self.received} valid={self.valid} "
                f"detected={self.detected} age_avg_ms={age_avg} age_max_ms={age_max} "
                f"window_received={self.window_received} "
                f"window_valid={self.window_valid} "
                f"window_age_avg_ms={window_avg} window_age_max_ms={window_max}"
            )
        else:
            stats = (
                f"STATS received={self.received} valid={self.valid} "
                f"detected={self.detected}"
            )
            if self.replay_delay is not None:
                stats += f" replay_delay_ms={self.replay_delay:.2f}"
            self.get_logger().info(stats)
        self.window_received = 0
        self.window_valid = 0
        self.window_age_sum = 0.0
        self.window_age_count = 0
        self.window_age_max = None

    def cache_image(self, message):
        self.latest_debug_image = message

    def save_snapshot(self, request, response):
        if self.latest_debug_image is None:
            if self.snapshot_input:
                detail = "no /ball/debug_image has been received yet"
            else:
                detail = "snapshot_input is false; restart with snapshot_input:=true"
            response.success = False
            response.message = f"Cannot save snapshot: {detail}"
            self.get_logger().warn(response.message)
            return response
        try:
            image = self.bridge.imgmsg_to_cv2(
                self.latest_debug_image, desired_encoding="bgr8"
            )
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            stamp = self.latest_debug_image.header.stamp
            path = self.snapshot_dir / f"snapshot_{stamp.sec}_{stamp.nanosec}.png"
            if not cv2.imwrite(str(path), image):
                raise OSError(f"OpenCV could not write {path}")
        except (OSError, ValueError) as error:
            response.success = False
            response.message = f"Cannot save snapshot: {error}"
            self.get_logger().error(response.message)
            return response
        response.success = True
        response.message = str(path.resolve())
        self.get_logger().info(f"Snapshot saved to {response.message}")
        return response


def main():
    rclpy.init()
    node = Preview()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        signal(SIGINT, SIG_IGN)
        node.trace.close()
        node.destroy_node()
        rclpy.try_shutdown()
