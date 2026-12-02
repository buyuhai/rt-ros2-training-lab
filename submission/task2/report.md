# 任务二证据：参数配置错误的检测与诊断

## 两份配置

- 比赛配置：`ros2_ws/src/ball_vision/config/competition.yaml`，显式写入 `minimum_fill: 0.58`。显式填写比赛配置是当前的使用约定。
- 调试配置：`ros2_ws/src/ball_vision/config/debug.yaml`，有意不写 `minimum_fill`，使用检测节点代码默认值 `0.58`。

启动器只校验已经提供的字段，单个字段缺失时会回退到代码默认值，不会因缺项报错。需要固定阈值复现比赛结果时应使用显式配置；仅调试并准备运行时改参时允许使用默认值。

## 比赛配置的错误启动

节点名错配：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/wrong_node.yaml"
```

输出（[完整日志](wrong_node.log)）：

```text
[ERROR] [launch]: Caught exception in launch (see debug for traceback):
config .../wrong_node.yaml does not target node 'detector' (found: old_detector);
ROS 2 silently ignores sections whose node name does not match
```

阈值写成整数：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/wrong_type.yaml"
```

输出（[完整日志](wrong_type.log)）：

```text
[ERROR] [launch]: Caught exception in launch (see debug for traceback):
config .../wrong_type.yaml: minimum_fill must be a float such as 0.5, got int 1
```

阈值越界（`1.01`，不是 `1.0`）：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/out_of_range.yaml"
```

输出（[完整日志](out_of_range.log)）：

```text
[ERROR] [launch]: Caught exception in launch (see debug for traceback):
config .../out_of_range.yaml: minimum_fill must be within [0, 1], got 1.01
```

三次启动均返回 `1`，日志中没有 `video_source`、`detector` 或 `preview` 进程启动，链路在检测开始前被阻止。`minimum_fill: 1.0` 是浮点且正好等于合法上界，不是越界值；运行中设为 `1.0` 会被接受，只是第 80 帧的填充率达不到该阈值，检测结果因此为空。

## 合法比赛配置启动

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  paused:=true config:="$PWD/ros2_ws/src/ball_vision/config/competition.yaml"
```

启动记录（[完整日志](competition_start.log)）：

```text
[video_source-1] process started
[detector-2] process started
[preview-3] process started
[detector-2] Effective detector parameters: ... minimum_fill=0.58 ...
```

## 调试模式默认值

`debug.yaml` 不写 `minimum_fill`。启动后核对：

```text
ros2 param get /detector minimum_fill
Double value is: 0.58
```

启动日志同样打印：

```text
Effective detector parameters: ... minimum_fill=0.58 ...
```

[完整运行日志](debug_runtime.log) 同时保留初始值、改为 `1.0` 和恢复 `0.58` 的三次生效记录。

## 运行中改参：片段 A 第 80 帧

使用 `trace_dir=runs/task2_debug` 生成 `source.csv` 和 `preview.csv`。循环播放时源端帧号累加，因此按 `logged_frame % 116 == 80` 取内容帧 80，并用 `source.csv` 的 `stamp_ns` 查 `preview.csv`。

| 阶段 | source.csv 日志帧 | 内容帧 | stamp_ns | preview.csv detections |
|---|---:|---:|---:|---:|
| 改参前 `minimum_fill=0.58` | 544 | 80 | 1796127820427207032 | 1 |
| 改为 `1.0`（合法上界）后 | 660 | 80 | 1796127825860555586 | 0 |
| 恢复 `0.58` 后 | 776 | 80 | 1796127829727211598 | 1 |

逐行数据见 [frame80_evidence.csv](frame80_evidence.csv)。

运行中命令：

```bash
ros2 param set /detector minimum_fill 1.0
# 第 80 帧检测由 1 个框变为空
ros2 param set /detector minimum_fill 0.58
# 下一轮第 80 帧恢复 1 个框
```

## 复跑入口

```bash
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash
cd ros2_ws && colcon build --symlink-install --packages-select ball_vision && cd ..
source ros2_ws/install/setup.bash

# 错误样例
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" config:="$PWD/cases/params/wrong_node.yaml"
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" config:="$PWD/cases/params/wrong_type.yaml"
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" config:="$PWD/cases/params/out_of_range.yaml"

# 合法比赛配置
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" config:="$PWD/ros2_ws/src/ball_vision/config/competition.yaml"

# 调试默认值 + trace
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/ros2_ws/src/ball_vision/config/debug.yaml" trace_dir:=runs/task2_debug
```
