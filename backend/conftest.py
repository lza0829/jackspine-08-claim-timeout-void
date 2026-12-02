"""pytest 引导：保证从任意目录调用 pytest 都能 import 到 app 包。"""
import sys
from pathlib import Path

后端根 = Path(__file__).resolve().parent
if str(后端根) not in sys.path:
    sys.path.insert(0, str(后端根))
