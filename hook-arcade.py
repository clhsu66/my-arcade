# hook-arcade.py
# Bundle Arcade data & submodules, but avoid the VERSION file collision.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Data files (images/sounds/etc.) EXCEPT the VERSION file that causes conflicts
datas = [t for t in collect_data_files("arcade", include_py_files=False)
         if not t[0].replace("\\", "/").endswith("/arcade/VERSION")]

# All arcade submodules, plus ensure GL backend is included
hiddenimports = collect_submodules("arcade") + ["arcade.gl.backends.opengl"]