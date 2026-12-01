from setuptools import setup

setup(
    name="ball_vision",
    version="0.1.0",
    packages=["ball_vision"],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/ball_vision"]),
        ("share/ball_vision", ["package.xml"]),
        ("share/ball_vision/launch", ["launch/ball_pipeline.launch.py"]),
        ("share/ball_vision/config", ["config/debug.yaml", "config/competition.yaml"]),
    ],
    install_requires=["setuptools"],
    entry_points={
        "console_scripts": [
            "video_source = ball_vision.video_source:main",
            "detector = ball_vision.detector:main",
            "preview = ball_vision.preview:main",
            "review = ball_vision.review:main",
            "review_client = ball_vision.review_client:main",
        ]
    },
)
