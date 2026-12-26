"""WaterDive — lightweight, open-source Linux computer-use assistant for Gemini and Claude."""

__version__ = "0.2.0"

from .config import Config, load_env_file

__all__ = ["Config", "load_env_file", "__version__"]
