import argparse
from pathlib import Path

from pipeline.config import load_config
from pipeline.context import StageContext
from pipeline.runner import run_pipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the local, file-based video dubbing pipeline."
    )
    parser.add_argument(
        "--input",
        type=Path,
        help="Source video file (defaults to workspace/input/source.mp4)",
    )
    parser.add_argument(
        "--target",
        default=None,
        help="Target language code (defaults to config.yaml; usually hi)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).with_name("config.yaml"),
        help="YAML configuration file",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        help="Override the configured workspace directory",
    )
    parser.add_argument(
        "--start-stage",
        type=int,
        default=1,
        choices=range(1, 8),
        help="First stage to run (1-7)",
    )
    parser.add_argument(
        "--end-stage",
        type=int,
        default=6,
        choices=range(1, 8),
        help="Last stage to run; defaults to Phase 1 audio-only delivery",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-run stages in the selected range instead of using valid cache entries",
    )
    return parser.parse_args()


def default_input_path(workspace: Path) -> Path:
    return workspace / "input" / "source.mp4"


def main() -> None:
    args = parse_args()
    config = load_config(args.config)
    workspace = (
        args.workspace.expanduser().resolve()
        if args.workspace
        else config["workspace_dir"]
    )
    input_video = (
        args.input.expanduser().resolve()
        if args.input
        else default_input_path(workspace).resolve()
    )
    if not input_video.is_file():
        raise FileNotFoundError(f"Input video not found: {input_video}")

    target_language = args.target or str(config.get("target_language", "hi"))
    context = StageContext(
        input_video=input_video,
        workspace=workspace,
        target_language=target_language,
        config=config,
    )
    run_pipeline(context, args.start_stage, args.end_stage, args.force)
    print(f"Outputs are in: {workspace}")


if __name__ == "__main__":
    main()
