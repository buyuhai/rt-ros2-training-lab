# 任务一证据：两种输入与参考录包回放

组合提交图：[combined.png](combined.png)

日志节选：[log-excerpt.txt](log-excerpt.txt)

## 两种输入模式

两种模式都使用同一个 `detector` 节点，并且 `/camera/image_raw` 始终只有一个发布者。

### 视频模式

```mermaid
flowchart LR
  V["video_source<br/>唯一 /camera/image_raw 发布者"] -->|"/camera/image_raw"| D["detector<br/>同一个检测节点"]
  D -->|"/ball/detection"| P["preview"]
  V -.->|"可选录制"| R["ros2 bag record"]
  D -.->|"可选录制"| R
```

启动方式：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4"
```

### 参考录包回放模式

```mermaid
flowchart LR
  B["ros2 bag play<br/>--topics /camera/image_raw<br/>唯一 /camera/image_raw 发布者"] -->|"原时间戳 /camera/image_raw"| D["detector<br/>同一个检测节点"]
  D -->|"/ball/detection<br/>重新生成"| N["新的 MCAP<br/>只录 /ball/detection"]
  D --> P["preview"]
  X["原录包 /ball/detection"] -.->|"不播放，不进入链路"| B
```

启动方式：

```bash
# 终端 1：关闭取图节点；use_live_age=auto 时自动进入回放模式
ros2 launch ball_vision ball_pipeline.launch.py use_video_source:=false

# 终端 2：等 detector 启动后，只回放原图
ros2 bag play assets/reference_bag --topics /camera/image_raw
```

回放只发布 `assets/reference_bag` 中的 `/camera/image_raw`；原来的 `/ball/detection` 不播放，由同一个检测节点重新计算后另行记录。

## 共用接口与时间戳约定

| 话题 | 类型 | 约定 |
|---|---|---|
| `/camera/image_raw` | `sensor_msgs/msg/Image` | `bgr8`，`header.frame_id=camera_optical_frame`；视频模式用当前时钟，回放模式保留录包历史时间戳 |
| `/ball/detection` | `vision_msgs/msg/Detection2DArray` | 每个已处理源帧一条；`header` 继承对应源图；未检出时 `detections=[]` |
| `/ball/debug_image` | `sensor_msgs/msg/Image` | 可选标注图，`header` 同样继承源图 |

回放按帧号查找时间戳，使用 `assets/reference_frames.csv` 的 `frame,stamp_ns,detections` 三列。帧号从 0 开始。

## 片段 A 关键帧

图片由参考录包原图生成，绿色框为回放重新计算的检测结果。

| 帧 | stamp_ns | 画面 | 参考录包检测消息 | 回放重算检测消息 |
|---:|---:|---|---|---|
| 80 | 1700000002666666666 | ![frame 80](frames/frame_080.png) | `detections=1`，`center=(108,82)`，`size=(60,60)` | `detections=1`，`center=(108,82)`，`size=(60,60)` |
| 94 | 1700000003133333333 | ![frame 94](frames/frame_094.png) | `detections=[]` | `detections=[]` |
| 104 | 1700000003466666666 | ![frame 104](frames/frame_104.png) | `detections=1`，`center=(47,111)`，`size=(70,70)` | `detections=1`，`center=(47,111)`，`size=(70,70)` |

三帧的 `header.frame_id` 均为 `camera_optical_frame`。第 94 帧的回放检测消息带有源图时间戳 `1700000003133333333`，且 `detections` 为空。

参考录包中的 `Detection2D` 没有 `results` 内容；当前检测节点会在框上附加 `class_id="basketball"`、`score=1.0`。这是消息元数据差异，框中心、尺寸和空/非空状态完全一致。

逐帧数据也可查看 [detections.csv](frames/detections.csv)。

## 配对比较

原录包：

- 232 条消息，时长 3.833 s
- `/camera/image_raw`：116 条
- `/ball/detection`：116 条

回放后单独录制的检测包：

- 116 条消息，时长 3.830 s
- 只有 `/ball/detection`，不包含原图或原检测消息

按 `header.stamp` 配对结果：

- 配对成功帧数：116
- 未配对帧数：0
- 未检出状态不一致：0
- 配对帧检测数量不一致：0
- 配对框坐标最大差值：0.000000 px

完整报告见 [replay-report.txt](replay-report.txt)。

## 链路就绪后的复跑

`replay_check.py` 现在先用 `--start-paused` 启动播放器，等 `detector`、`preview` 和录制订阅就绪，再等待 3 秒（`--startup-delay`，默认 3）后调用 `/rosbag2_player/resume` 放出首帧。这样首帧不会在 DDS 发现完成前被丢弃。

```bash
rm -rf runs/task01_replay_ready
python3 ros2_ws/scripts/replay_check.py assets/reference_bag runs/task01_replay_ready \
  --config cases/params/explicit_default.yaml
```

本次复跑输出 `runs/task01_replay_ready/`：源端 116 帧、重新计算 116 条检测消息、配对 116、未配对 0、状态不一致 0、框坐标最大差值 0.000000 px。`play.log` 记录播放器先暂停、约 3 秒后 `Resuming play.`；`launch.log` 的预览统计最终为 `received=116 valid=116`。启动与统计节选见 [log-excerpt.txt](log-excerpt.txt)。

## 复跑方式

```bash
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash

# 视频模式
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4"

# 录包回放 + 单独录制重新检测结果 + 按时间戳比较
rm -rf runs/task01_replay
python3 ros2_ws/scripts/replay_check.py assets/reference_bag runs/task01_replay \
  --config cases/params/explicit_default.yaml
```

`--config cases/params/explicit_default.yaml` 用于显式固定参考录包生成时的 `minimum_fill=0.58`；包内调试配置不写该字段，也使用代码默认值 0.58。
