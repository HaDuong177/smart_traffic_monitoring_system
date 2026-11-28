"""Pipeline nhận diện biển số bản tối giản để học."""

from .config import Config, load_config
from .pipeline import VideoPlatePipeline

__all__ = ["Config", "VideoPlatePipeline", "load_config"]
__version__ = "2.0.0"
