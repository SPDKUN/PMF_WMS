"""pytest 配置：让 app 包可被导入（从 graph-service 根目录运行 pytest）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
