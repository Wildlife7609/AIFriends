"""
测试公共工具：用假的 Gemini 代替真实调用，测试不花钱、不受额度限制、结果稳定。
真实 Gemini 的连通性检查见 tests/diagnostics/。
"""
import json
from types import SimpleNamespace
from typing import Any, Iterator, Optional

from django.test import RequestFactory
from google.genai import errors as genai_errors
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from rest_framework.test import force_authenticate

FAKE_KEY = "AIzaSy" + "TestOnlyKey0000000000000000abcd"
# Google 返回的"搜索建议"HTML（真实内容是带 Google 样式的搜索词按钮）
FAKE_SEARCH_SUGGESTIONS = '<div class="container"><a class="chip" href="https://www.google.com/search?q=fake">fake</a></div>'
# 1x1 PNG
FAKE_IMAGE_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000100e221bc330000000049454e44ae426082"
)


def quota_error(message: str = "You exceeded your current quota.") -> genai_errors.ClientError:
    return genai_errors.ClientError(
        429, {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'message': message, 'details': []}}
    )


def server_busy_error() -> genai_errors.ServerError:
    return genai_errors.ServerError(503, {'error': {
        'code': 503, 'status': 'UNAVAILABLE',
        'message': 'This model is currently experiencing high demand. Please try again later.',
    }})


def free_tier_image_error() -> genai_errors.ClientError:
    return quota_error(
        "Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, "
        "limit: 0, model: gemini-3.1-flash-lite-image"
    )


class FakeGemini(BaseChatModel):
    """
    代替 ChatGoogleGenerativeAI 的假聊天模型。
    - 被强制调用 generate_selfie 时，返回这个工具调用；
    - 绑定了 google_search 且 search_fails=True 时，像免费 Key 一样抛出 429；
    - 绑定了 google_search 且 searches=True 时，像真的搜索过一样返回 grounding_metadata；
    - 其余情况流式返回 reply。
    calls 记录每次调用时的工具设置和系统提示，供测试检查。
    """
    reply: str = "Hello from the fake model"
    search_fails: bool = False
    searches: bool = True  # 开着联网时模型是否真的搜索（False：模型判断不需要搜索）
    fail_with: Any = None  # 设置后每次调用都抛出这个异常（模拟 Google 服务器错误等）
    tool_choice: Optional[str] = None
    with_search: bool = False
    calls: list = []

    @property
    def _llm_type(self) -> str:
        return "fake-gemini"

    def bind_tools(self, tools, tool_choice=None, **kwargs):
        with_search = any(isinstance(t, dict) and 'google_search' in t for t in tools)
        return self.model_copy(update={'tool_choice': tool_choice, 'with_search': with_search})

    def _respond(self, messages) -> AIMessage:
        system = next((m.content for m in messages if isinstance(m, SystemMessage)), '')
        self.calls.append({'tool_choice': self.tool_choice, 'with_search': self.with_search, 'system': system})
        if self.fail_with is not None:
            raise self.fail_with
        if self.with_search and self.search_fails:
            raise quota_error()
        if self.tool_choice == 'generate_selfie':
            return AIMessage(content='', tool_calls=[{
                'name': 'generate_selfie', 'args': {'scene_description': 'on a beach at sunset'},
                'id': 'call_selfie', 'type': 'tool_call',
            }])
        metadata = {}
        if self.with_search and self.searches:
            metadata['grounding_metadata'] = {
                'web_search_queries': ['fake search query'],
                'grounding_chunks': [{'web': {'title': 'example.com', 'uri': 'https://example.com/x'}}],
                'search_entry_point': {'rendered_content': FAKE_SEARCH_SUGGESTIONS},
            }
        return AIMessage(content=self.reply, response_metadata=metadata)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._respond(messages))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs) -> Iterator[ChatGenerationChunk]:
        message = self._respond(messages)
        if message.tool_calls:
            call = message.tool_calls[0]
            yield ChatGenerationChunk(message=AIMessageChunk(content='', tool_call_chunks=[{
                'name': call['name'], 'args': json.dumps(call['args']), 'id': call['id'], 'index': 0,
            }]))
            return
        words = message.content.split(' ')
        for i, word in enumerate(words):
            metadata = message.response_metadata if i == len(words) - 1 else {}
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + ' ', response_metadata=metadata))


class FakeGenaiClient:
    """代替 gemini_client(api_key) 返回的客户端：生成图片、语音识别等直接调用。"""

    def __init__(self, text: str = '', image: Optional[bytes] = None, error: Optional[Exception] = None):
        self._text, self._image, self._error = text, image, error
        self.models = self
        self.calls: list = []  # 每次 generate_content 的参数，供测试检查

    def generate_content(self, **kwargs) -> Any:
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        parts = []
        if self._image:
            parts.append(SimpleNamespace(inline_data=SimpleNamespace(data=self._image), text=None))
        return SimpleNamespace(
            text=self._text,
            candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts))],
        )


def call_view(view, method, user=None, data=None, query=None, raw_body=None, content_type='application/json'):
    factory = RequestFactory()
    if method == 'get':
        request = factory.get('/test/', query or {})
    elif raw_body is not None:
        request = factory.post('/test/' + ('?' + '&'.join(f'{k}={v}' for k, v in (query or {}).items()) if query else ''),
                               data=raw_body, content_type=content_type)
    else:
        request = factory.post('/test/', data=json.dumps(data or {}), content_type='application/json')
    if user:
        force_authenticate(request, user=user)
    return view.as_view()(request)


def sse_events(response) -> list:
    """把流式聊天响应解析成事件列表（每个 data: {...} 一项）。"""
    events = []
    for chunk in response.streaming_content:
        for line in chunk.decode().splitlines():
            if line.startswith('data: {'):
                events.append(json.loads(line[len('data: '):]))
    return events
