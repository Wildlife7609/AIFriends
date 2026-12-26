"""
全站所有 Gemini 模型名称的唯一定义处。
以后 Google 退役旧模型或升级新版本，只需要改这一个文件，不用在业务代码里到处找。
"""

# 聊天主模型 & 长期记忆提取（记忆总结为轻量事实抽取，使用 Flash-Lite 降本）
CHAT_MODEL = 'gemini-3.6-flash'
MEMORY_MODEL = 'gemini-3.5-flash-lite'

# 语音识别（ASR）与流式语音合成（TTS）
ASR_MODEL = 'gemini-3.5-flash-lite'
TTS_MODEL = 'gemini-3.8-flash-lite-tts'

# 角色背景资料（lore）向量检索
EMBEDDING_MODEL = 'gemini-embedding-2'

# 📷 聊天照片与角色预览图（实测 3:4 1K 约 4–6 秒）
IMAGE_MODEL = 'gemini-3.1-flash-lite-image'

# 页面自定义背景的高清（2K）选项：比 Lite 慢，不适合聊天照片，适合偶尔生成页面背景
HD_IMAGE_MODEL = 'gemini-nano-banana-3'
