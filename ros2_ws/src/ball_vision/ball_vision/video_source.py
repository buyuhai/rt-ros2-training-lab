import math
from pathlib import Path
from signal import SIG_IGN, SIGINT, signal
from time import monotonic

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image

from .trace import Trace, image_qos, stamp_ns


class VideoSource(Node):
    def __init__(self):
        super().__init__("video_source")
        path = str(Path(self.declare_parameter("video", "").value).expanduser())
        fps = self.declare_parameter("fps", 30.0).value
        self.declare_parameter("paused", False)
        self.loop = self.declare_parameter("loop", True).value
        self.publish_images = self.declare_parameter("publish_images", False).value
        trace_dir = self.declare_parameter("trace_dir", "").value
        if not path:
            raise ValueError("video parameter is empty; pass video:=/path/to/clip.mp4")
        if type(fps) is not float or not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"fps must be a finite positive float, got {fps!r}")
        self.video = cv2.VideoCapture(path)
        if not self.video.isOpened():
            raise ValueError(f"video parameter is not a readable video file: {path!r}")
        self.trace = Trace(trace_dir, "source", ["frame", "stamp_ns"])
        self.bridge = CvBridge()
        self.publisher = None
        if self.publish_images:
            self.publisher = self.create_publisher(Image, "/camera/image_raw", image_qos(10))
        self.frame = 0
        self.loops = 0
        self.paused = False
        self.next_report = monotonic() + 1.0
        self.timer = self.create_timer(1 / fps, self.read_frame)
        self.get_logger().info(
            f"Source started at {fps:g} fps from {path}; "
            f"loop={self.loop} publish_images={self.publish_images}"
        )

    def read_frame(self):
        paused = self.get_parameter("paused").value
        if paused != self.paused:
            self.paused = paused
            self.get_logger().info("PAUSED" if paused else "RESUMED")
        if paused:
            return
        ok, image = self.video.read()
        if not ok and self.loop:
            self.loops += 1
            self.get_logger().info(f"END_OF_INPUT frames={self.frame}; looping")
            self.video.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, image = self.video.read()
        if not ok:
            self.timer.cancel()
            self.get_logger().info(f"END_OF_INPUT frames={self.frame}")
            return
        self.frame += 1
        if self.publish_images:
            msg = self.bridge.cv2_to_imgmsg(image, encoding="bgr8")
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = "camera_optical_frame"
            self.publisher.publish(msg)
            self.trace.write(self.frame - 1, stamp_ns(msg.header))
        now = monotonic()
        if now >= self.next_report:
            self.get_logger().info(f"Frame {self.frame} loop {self.loops}")
            self.next_report = now + 1.0

    def close(self):
        self.trace.close()
        self.video.release()


def main():
    rclpy.init()
    node = VideoSource()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        signal(SIGINT, SIG_IGN)
        node.close()
        node.destroy_node()
        rclpy.try_shutdown()
