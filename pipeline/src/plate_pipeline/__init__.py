"""Offline vehicle and license-plate recognition pipeline."""

from .config import AppConfig, ConfigError, load_config
from .image import ImagePlatePipeline
from .pipeline import VideoPlatePipeline
from .schemas import RunResult

__all__ = [
    "AppConfig",
    "ConfigError",
    "ImagePlatePipeline",
    "RunResult",
    "VideoPlatePipeline",
    "load_config",
]
__version__ = "0.1.0"
