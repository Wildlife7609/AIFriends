"""诊断脚本的公共工具：读取测试用的 Gemini Key，防止误改与线上共用的数据。"""
import os
import sys
from pathlib import Path

from django.conf import settings

KEY_FILE = Path(os.environ.get("GEMINI_KEY_FILE", "~/.config/aifriends/free-test-key")).expanduser()


def load_test_key() -> str:
    """读取测试用 Key（不打印 Key 本身）。"""
    # 优先读专用文件：shell 配置里可能残留旧的 GEMINI_API_KEY，会误导测试结果
    if KEY_FILE.exists() and KEY_FILE.read_text().strip():
        print(f"使用 Key 文件: {KEY_FILE}")
        return KEY_FILE.read_text().strip()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        sys.exit(f"没有找到 Key：请把 Key 保存到 {KEY_FILE}，或设置 GEMINI_API_KEY")
    print("使用环境变量 GEMINI_API_KEY")
    return key


def refuse_if_shared_storage(script_name: str) -> None:
    """
    本地开发默认和线上共用同一个 GCS 存储桶（背景资料索引、图片都在里面），
    而本地和线上的角色 ID 会重叠。会写入存储的诊断脚本在这种情况下必须停止。
    """
    if getattr(settings, 'USE_GCS', False):
        sys.exit(
            f"❌ 已停止 {script_name}：当前 USE_GCS=True，背景资料索引存在与线上共用的存储桶 "
            f"{getattr(settings, 'GS_BUCKET_NAME', '')} 中，测试数据可能覆盖线上角色的索引。\n"
            f"   改用本地存储运行：USE_GCS=False python -m tests.diagnostics.{script_name}"
        )
