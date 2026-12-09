"""Download the Demucs model weights the AI build ships with, into a folder the app reads.

Usage: python3 packaging/fetch_demucs_models.py <dest_dir>
The app points TORCH_HOME at <dest_dir>/torch, so Demucs finds the weights without a network.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aud_2_sbd import constants  # noqa: E402


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 packaging/fetch_demucs_models.py <dest_dir>")
    dest = Path(sys.argv[1])
    os.environ["TORCH_HOME"] = str(dest / "torch")
    from demucs.pretrained import get_model
    for name in constants.DEMUCS_MODELS:
        get_model(name)
        print("fetched", name)


if __name__ == "__main__":
    main()
