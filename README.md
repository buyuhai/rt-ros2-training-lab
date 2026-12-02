# ROS 2 基础练习

配合 RT 视觉组 《ROS 2 基础》 使用。四题共用一个工作空间，各自从下列起点复跑。实验产物放在 `runs/`，提交的配置、代码和验收摘要按题号整理。

## 从干净工作空间开始

使用 WSL Ubuntu 24.04、ROS 2 Jazzy 和系统 Python。先退出上一课的 Python 虚拟环境。在个人 Fork 中建立工作分支，以下命令均从仓库根目录开始。

```bash
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths ros2_ws/src --ignore-src -r -y
cd ros2_ws
colcon build --symlink-install
cd ..
source ros2_ws/install/setup.bash

ros2 pkg prefix ball_vision
ros2 pkg executables ball_vision
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4"
```

构建成功后，`ros2 pkg prefix ball_vision` 应指向 `ros2_ws/install/ball_vision`，`ros2 pkg executables` 应列出 `video_source`、`detector`、`preview`、`review` 和 `review_client`。原离线程序的 `python3 -m basketball --output-dir ...` 入口在其原仓库根目录保持不变；ROS 2 节点复用同一份 `detect_ball`，不改变检测算法和离线运行方式。

链路运行时另开终端检查：

```bash
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash
ros2 topic hz /camera/image_raw
ros2 topic type /ball/detection
ros2 run rqt_image_view rqt_image_view /ball/debug_image
```

`/ball/detection` 的 header 继承源图像；没有检出时仍发布 `detections=[]` 的空数组，表示该帧已处理但没有目标。

缺少工具时可用 APT 安装 `python3-rosdep` 和 `python3-colcon-common-extensions`。首次使用 rosdep 时先运行 `sudo rosdep init`，再运行 `rosdep update --rosdistro jazzy`。图形巡检可用 `ros-jazzy-rqt-graph` 和 `ros-jazzy-rqt-image-view`。每个新终端先加载本工作空间的 `install/setup.bash`。如果与别的实验互相发现，给本实验所有终端使用相同、独立的 `ROS_DOMAIN_ID`，结束一题后停止本题节点再开下一题。

## 任务一　替换视觉链路的输入源

预置链路支持两种输入，两种模式都只启动一个原图发布者，并共用同一个 `detector` 节点：

```bash
# 视频输入：video_source 是唯一原图发布者
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4"

# 参考录包回放：终端 1 关闭取图节点
ros2 launch ball_vision ball_pipeline.launch.py use_video_source:=false
# 终端 2：等 detector 就绪后，只回放录包中的原图
ros2 bag play assets/reference_bag --topics /camera/image_raw
```

回放时原录包的 `/ball/detection` 不进入链路。两种模式的发布者链路图、80/94/104 帧画面与对应检测消息见 [任务一证据](submission/task1/report.md)。

训练现场按下面方式录制两个话题：

```bash
# 终端 1：启动链路
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4"
# 终端 2：录制现场，Ctrl-C 结束
ros2_ws/scripts/record.sh runs/session
```

回放检查脚本会关闭取图节点，只播放原录包的 `/camera/image_raw`，把重新计算的 `/ball/detection` 单独录到 `replay_detections/`，再按时间戳生成 `report.txt`：

```bash
python3 ros2_ws/scripts/replay_check.py runs/session runs/replay_check
# 对照预置录包时，用生成参考结果时的阈值
python3 ros2_ws/scripts/replay_check.py assets/reference_bag runs/task01_replay \
  --config cases/params/explicit_default.yaml
```

脚本报告原录包消息数和时长，以及配对成功帧数、未配对帧数、未检出状态不一致数和配对框坐标最大差值。每次执行使用新的输出目录；已有的原结果和重新计算结果始终分属两个 MCAP 包。脚本先用暂停状态启动播放器，等检测、预览和录制订阅就绪，再等待 3 秒（`--startup-delay`，默认 3）后恢复播放，因此首帧不会在 DDS 发现完成前丢失。也可以对已有两个包单独运行 `python3 ros2_ws/scripts/compare_replay.py <original> <recomputed>`。

接口约定为 `/camera/image_raw` 的 `sensor_msgs/msg/Image` 和 `/ball/detection` 的 `vision_msgs/msg/Detection2DArray`，供图和检测结果使用同一份源图时间戳与坐标系名。回放的历史时间戳仍用于配对，回放模式可通过预览节点的 `use_live_age` 参数关闭实时年龄判定。

两种模式共用同一个入口；`use_video_source:=false` 关闭取图节点，`use_live_age` 的默认值 `auto` 跟随该开关进入回放模式，不再做实时年龄判定。回放滞后另行记录在 `preview.csv` 的 `replay_delay_ms` 列和 `STATS ... replay_delay_ms=...` 日志中。

运行时用 `ros2 param set /video_source paused true` 暂停取图，再设为 `false` 恢复；暂停后预览先报告 `STALE`，超过 0.5 秒没有新结果再报告 `STREAM_LOST`，恢复供图后回到正常检测状态。

片段 A 从 0 数帧，验收帧为 80、94、104。参考帧对照见 `assets/reference_frames.csv`，三帧的 `stamp_ns` 分别为 `1700000002666666666`、`1700000003133333333`、`1700000003466666666`。三帧分别对应球可见、完全出画、重新入画。视频顺序播放时可降低 `fps` 观察，录包可降低回放倍率。第 94 帧仍应有对应检测消息，且 `detections` 为空。实际证据以检测消息为准。

## 任务二　参数配置错误的检测与诊断

比赛配置为 `ros2_ws/src/ball_vision/config/competition.yaml`，显式写入 `minimum_fill: 0.58`；显式填写比赛配置是当前的使用约定。调试配置为 `ros2_ws/src/ball_vision/config/debug.yaml`，有意不写 `minimum_fill`，因此使用检测节点代码默认值 `0.58`。启动器只校验已经提供的字段，单个字段缺失时会回退到代码默认值，不会因缺项报错。需要固定阈值复现比赛结果时应显式配置；仅调试、准备运行时改参时可以使用默认值。

`minimum_fill` 的合法范围是 `[0, 1]`：`1.0` 是合法上界，运行时设为 `1.0` 会让第 80 帧检测结果为空；`1.01` 才是越界值，启动时会报 `minimum_fill must be within [0, 1], got 1.01`。

比赛模式的合法启动：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/ros2_ws/src/ball_vision/config/competition.yaml"
```

用仓库提供的错误样例测试启动校验：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/wrong_node.yaml"
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/wrong_type.yaml"
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/cases/params/out_of_range.yaml"
```

节点名错配会报出配置未指向 `detector`，阈值写成整数会报出期望浮点数，`1.01` 越界会报出合法范围 `[0, 1]`；三者都会在检测节点启动前中止链路。完整错误输出和合法启动记录见 [任务二证据](submission/task2/report.md)。

调试模式核对默认值并运行片段 A：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  config:="$PWD/ros2_ws/src/ball_vision/config/debug.yaml" trace_dir:=runs/task2_debug
ros2 param get /detector minimum_fill   # 0.58
```

运行时改参并对照第 80 帧：

```bash
ros2 param set /detector minimum_fill 1.0
# 片段 A 第 80 帧的检测结果变为空
ros2 param set /detector minimum_fill 0.58
```

视频模式用 `trace_dir` 生成 `source.csv` 和 `preview.csv`。帧号从 0 开始；取 `source.csv` 中第 80 帧的 `stamp_ns`，到 `preview.csv` 查同一时间戳的 `detections`。循环播放时源端帧号会累加，因此后续循环要按帧号取模或查找对应的新 `stamp_ns`。

## 任务三　保存训练快照与复查录像

预览节点提供 `/preview/save_snapshot` 服务，类型为 `std_srvs/srv/Trigger`。启动时先暂停供图，可以验证“尚未收到图像”的失败应答：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  paused:=true snapshot_input:=true snapshot_dir:=runs/snapshots review:=true

ros2 service call /preview/save_snapshot std_srvs/srv/Trigger "{}"
# 预期 success=false，message 说明尚未收到 /ball/debug_image
```

恢复供图并在画面有检测圈后再次调用：

```bash
ros2 param set /video_source paused false
ros2 service call /preview/save_snapshot std_srvs/srv/Trigger "{}"
```

成功应答的 `message` 是保存路径，文件位于 `snapshot_dir`（默认 `runs/snapshots/`），打开后应看到检测圈。还未收到图像或未开启 `snapshot_input` 时，服务返回 `success=false` 和具体原因。

复查录像使用 `/ball/review` 动作。动作帧号从 0 开始，两个起始用例：

```bash
ros2 run ball_vision review_client "$PWD/assets/reference_bag" --start-frame 75 --frame-count 30
ros2 run ball_vision review_client "$PWD/assets/reference_bag" --start-frame 15 --frame-count 90 --cancel-after 0.5
```

客户端会打印每 10 帧的进度、最终状态和统计。两次终态分别应为 `SUCCEEDED` 和 `CANCELED`，取消时的统计只覆盖已经处理的帧。快照是一次请求/应答，用服务；复查是长任务，需要进度和取消，用动作。

服务应答、保存的标注图、两次复查的进度和结果见 [任务三证据](submission/task3/report.md)。

## 任务四　预览实时性与复盘完整性的验证

预览结果有效期定义为 **100 ms**：从源端发布原图的时间戳到预览收到对应检测结果，年龄超过 100 ms 即视为过期。两组都使用片段 A、30 FPS、单帧处理时间 50 ms、Best Effort、图像订阅深度 1、有效期 100 ms。

基线是已有的按序处理队列，最多保留 10 个待处理帧；候选方案只保留 1 个最新待处理帧。两者的原图录包都独立订阅 `/camera/image_raw`：

```bash
# 片段 A 基线：fifo，pending_depth=10
python3 ros2_ws/scripts/benchmark.py assets/clip_a.mp4 runs/task04_a_fifo \
  --policy fifo --delay-ms 50 --valid-age-ms 100

# 片段 A 候选：latest，pending_depth=1
python3 ros2_ws/scripts/benchmark.py assets/clip_a.mp4 runs/task04_a_latest \
  --policy latest --delay-ms 50 --valid-age-ms 100

# 选定方案后用片段 B 复验
python3 ros2_ws/scripts/benchmark.py assets/clip_b.mp4 runs/task04_b_latest \
  --policy latest --delay-ms 50 --valid-age-ms 100
```

工具等待录包发现原图和检测两个话题后才启动供图。每次运行用一个新目录。除 `--policy` 和输入片段外，其余订阅深度、负载、有效期和统计代码保持一致。录包独立订阅 `/camera/image_raw`，检测端丢帧不影响原始帧入包。

`summary.csv` 汇总源端实际发布帧数、处理、跳过、有效结果、年龄平均值/最大值/P95、原图入包和缺录数量。`missing_raw.csv` 列出具体缺录源帧；`launch.log` 留有实际队列设置与预览状态。预览每秒输出 `STATS`：`received`/`valid`/`age_avg_ms`/`age_max_ms` 为整轮累计值，`window_received`/`window_valid`/`window_age_avg_ms`/`window_age_max_ms` 为最近一秒的窗口值。帧龄统计仅按预览收到的结果计算，分母使用源端实际发布的帧数。

暂停恢复用循环播放的链路单独观察：暂停供图约 2 秒后恢复，核对 `STALE`、`STREAM_LOST` 和新结果恢复。三次数据和暂停状态记录见 [任务四证据](submission/task4/report.md)。

## 素材与提交

[素材说明与来源](assets/README.md)列出两段输入、验收帧和录包构成。不要提交 `build/`、`install/`、`log/` 或运行时生成的录包。可用 [测量记录表](submission/task4/metrics.csv)填写 A 的两组和 B 的复验。修改个人 README，列出你提交的四题入口和复跑参数。

工作分支直达链接：<https://github.com/buyuhai/rt-ros2-training-lab/tree/feat/homework4-submissions>

节点框架源于 RT 视觉组 [篮球检测 ROS 2 示范](https://github.com/Ecrypted-Data/rt-basketball-output-lab/tree/bf48abf5de2e0d5f32d2bb0fd86c30b7080580d9/ros2_ws)。本仓库使用另两段录像和相应的起始配置。
