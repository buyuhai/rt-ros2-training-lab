from queue import Empty, Full, Queue
from signal import SIG_IGN, SIGINT, signal
from threading import Event, Thread
from time import perf_counter, sleep

import cv2
import rclpy
from cv_bridge import CvBridge
from rcl_interfaces.msg import SetParametersResult
from rclpy.node import Node
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

from .detection import detect_ball
from .parameters import DETECTOR_DEFAULTS, ParameterError, validate_detector
from .trace import Trace, image_qos, stamp_ns


class Detector(Node):
    def __init__(self):
        super().__init__("detector")
        depth = self.declare_parameter("subscription_depth", 1).value
        self.policy = self.declare_parameter("pending_policy", "inline").value
        delay_ms = self.declare_parameter("simulated_delay_ms", 0).value
        if type(delay_ms) is not int or delay_ms < 0:
            raise ValueError(
                f"simulated_delay_ms must be a non-negative integer, got {delay_ms!r}"
            )
        self.delay = delay_ms / 1000.0
        trace_dir = self.declare_parameter("trace_dir", "").value
        self.declare_parameters("", list(DETECTOR_DEFAULTS.items()))
        if self.policy not in ("inline", "fifo", "latest") or depth < 1:
            raise ValueError(
                "Expected a positive subscription depth and inline, fifo, or latest."
            )
        try:
            self.thresholds = validate_detector({
                name: self.get_parameter(name).value for name in DETECTOR_DEFAULTS
            })
        except ParameterError as error:
            raise ValueError(f"Invalid detector configuration: {error}") from error
        self.get_logger().info(
            f"Effective detector parameters: {self.describe_thresholds()}"
        )
        self.add_on_set_parameters_callback(self.validate)
        self.add_post_set_parameters_callback(self.load_thresholds)
        self.bridge = CvBridge()
        self.trace = Trace(trace_dir, "detector", ["stamp_ns", "enqueue_ns", "start_ns", "output_ns"])
        self.output = self.create_publisher(Detection2DArray, "/ball/detection", 10)
        self.debug = self.create_publisher(Image, "/ball/debug_image", image_qos(1))
        self.stop = Event()
        self.worker = None
        self.pending_depth = {"inline": 0, "fifo": 10, "latest": 1}[self.policy]
        if self.pending_depth:
            self.pending = Queue(maxsize=self.pending_depth)
            self.worker = Thread(target=self.drain, name="detection-worker", daemon=True)
            self.worker.start()
        self.create_subscription(Image, "/camera/image_raw", self.receive, image_qos(depth))
        self.get_logger().info(
            f"subscription_depth={depth} pending_policy={self.policy} "
            f"pending_depth={self.pending_depth} simulated_delay_ms={delay_ms}"
        )

    def describe_thresholds(self):
        return ", ".join(f"{name}={value}" for name, value in self.thresholds.items())

    def validate(self, parameters):
        proposed = self.thresholds | {
            p.name: p.value for p in parameters if p.name in DETECTOR_DEFAULTS
        }
        try:
            validate_detector(proposed)
        except ParameterError as error:
            self.get_logger().error(f"Rejected parameter update: {error}")
            return SetParametersResult(successful=False, reason=str(error))
        return SetParametersResult(successful=True)

    def load_thresholds(self, parameters):
        updated = {p.name: p.value for p in parameters if p.name in DETECTOR_DEFAULTS}
        if not updated:
            return
        try:
            self.thresholds = validate_detector(self.thresholds | updated)
        except ParameterError:
            return
        self.get_logger().info(
            f"Effective detector parameters: {self.describe_thresholds()}"
        )

    def receive(self, msg):
        queued_ns = self.get_clock().now().nanoseconds
        if self.policy == "inline":
            self.process(msg, queued_ns)
            return
        try:
            self.pending.put_nowait((msg, queued_ns))
        except Full:
            if self.policy == "fifo":
                return
            try:
                self.pending.get_nowait()
            except Empty:
                pass
            self.pending.put_nowait((msg, queued_ns))

    def drain(self):
        while not self.stop.is_set():
            try:
                msg, queued_ns = self.pending.get(timeout=0.1)
            except Empty:
                continue
            self.process(msg, queued_ns)

    def process(self, msg, queued_ns):
        start_ns = self.get_clock().now().nanoseconds
        started = perf_counter()
        frame = self.bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
        ball = detect_ball(frame, **self.thresholds)
        output = Detection2DArray()
        output.header = msg.header
        if ball is not None:
            det = Detection2D()
            det.header = msg.header
            det.bbox.center.position.x = float(ball.x)
            det.bbox.center.position.y = float(ball.y)
            det.bbox.size_x = float(2 * ball.radius)
            det.bbox.size_y = float(2 * ball.radius)
            hypothesis = ObjectHypothesisWithPose()
            hypothesis.hypothesis.class_id = "basketball"
            # Threshold detector: an accepted region is reported as a binary 1.0.
            hypothesis.hypothesis.score = 1.0
            det.results.append(hypothesis)
            output.detections.append(det)
        if self.debug.get_subscription_count():
            marked = frame.copy()
            if ball is not None:
                cv2.circle(marked, (ball.x, ball.y), ball.radius, (40, 255, 40), 4)
            debug_msg = self.bridge.cv2_to_imgmsg(marked, encoding="bgr8")
            debug_msg.header = msg.header
            self.debug.publish(debug_msg)
        remaining = self.delay - (perf_counter() - started)
        if remaining > 0:
            sleep(remaining)
        self.output.publish(output)
        self.trace.write(stamp_ns(msg.header), queued_ns, start_ns, self.get_clock().now().nanoseconds)

    def close(self):
        self.stop.set()
        if self.worker is not None:
            self.worker.join()
        self.trace.close()


def main():
    rclpy.init()
    node = Detector()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        signal(SIGINT, SIG_IGN)
        node.close()
        node.destroy_node()
        rclpy.try_shutdown()
