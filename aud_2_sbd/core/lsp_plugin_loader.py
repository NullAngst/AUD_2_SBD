"""Find the bundled LSP Plugins VST3 and load plugins from it through pedalboard.

Running from the AppImage, the bundle sits in the app folder. Running from source, the
AUD_2_SBD_LSP_VST3 variable or the usual VST3 folders are searched.
"""
import ctypes
import os
from pathlib import Path

import numpy as np

from aud_2_sbd import constants

SEARCH = (Path.home() / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3"), Path("/usr/lib64/vst3"))


def bundle_path():
    explicit = os.environ.get(constants.LSP_VST3_ENV_VAR)
    if explicit and Path(explicit).exists():
        return Path(explicit)
    bundle = os.environ.get(constants.BUNDLE_ENV_VAR)
    if bundle:
        p = Path(bundle) / constants.LSP_VST3_RELATIVE
        if p.exists():
            return p
    for folder in SEARCH:
        p = folder / "lsp-plugins.vst3"
        if p.exists():
            return p
    return None


def available():
    return bundle_path() is not None


_preloaded = False


def _preload_bundled_libs():
    """LSP's VST3 needs libsndfile. The AppImage ships one (its codecs found through RUNPATH $ORIGIN);
    loading it here first, by full path, lets the plugin bind to it by soname without setting
    LD_LIBRARY_PATH, which would leak into every program the app launches. A host libsndfile is used
    when there is no bundle."""
    global _preloaded
    if _preloaded:
        return
    _preloaded = True
    bundle = os.environ.get(constants.BUNDLE_ENV_VAR)
    if not bundle:
        return
    lib = Path(bundle) / constants.BUNDLED_LIB_DIR / "libsndfile.so.1"
    if lib.exists():
        ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)


def load(name):
    import pedalboard
    _preload_bundled_libs()
    path = bundle_path()
    if path is None:
        raise FileNotFoundError("LSP Plugins VST3 bundle not found")
    plugin = pedalboard.load_plugin(str(path), plugin_name=name)
    set_params(plugin, constants.LSP_LOAD_DEFAULTS.get(name, {}))
    return plugin


def set_params(plugin, values):
    """Set parameters by their pedalboard names. Unknown names raise, so renames upstream fail loudly
    in the CI plugin load test instead of silently doing nothing."""
    for key, value in values.items():
        if key not in plugin.parameters:
            raise KeyError(f"{key} is not a parameter of this LSP plugin")
        setattr(plugin, key, value)


class PluginProcessor:
    """Streams (frames, channels) float32 blocks through a pedalboard plugin."""

    def __init__(self, plugin, sr):
        self.plugin = plugin
        self.sr = sr

    def process(self, block):
        y = self.plugin.process(np.ascontiguousarray(block.T, dtype=np.float32), self.sr, reset=False)
        return np.ascontiguousarray(y.T, dtype=np.float32)

    def reset(self):
        self.plugin.reset()
