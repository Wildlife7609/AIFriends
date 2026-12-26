<script setup>
import { KeyRound, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useGeminiKeyStore } from '@/stores/geminiKey'
import { getGeminiKey } from '@/modules/account.js'

const user = useUserStore()
const geminiKey = useGeminiKeyStore()
const route = useRoute()
const dismissed = ref(false)

let fetchSeq = 0

// 登出清理由 user.logout() 统一负责；这里在切换账号/登录时重置本地关闭态并拉取新账号的 Key 状态
watch(() => user.id, async (id) => {
    const seq = ++fetchSeq
    dismissed.value = false
    if (!id) return
    geminiKey.reset()
    try {
        const status = await getGeminiKey()
        if (seq !== fetchSeq || user.id !== id) return
        geminiKey.setStatus(status)
    } catch {
        // 查询失败时不打扰用户，等到真正使用 AI 功能出错时再提示
    }
}, { immediate: true })

watch(() => geminiKey.problem, (msg) => {
    if (msg) dismissed.value = false
})

const message = computed(() => {
    if (geminiKey.problem) return geminiKey.problem
    if (geminiKey.hasKey === false) {
        return 'Chatting, voice and image features use your own Gemini API key. Add yours to get started.'
    }
    return ''
})

const visible = computed(() =>
    user.isLogin() && !dismissed.value && !!message.value && (route.name !== 'profile' || !!geminiKey.problem)
)

function dismiss() {
    dismissed.value = true
    geminiKey.clearProblem()
}
</script>

<template>
    <!-- 浮在页面上方，不占用布局，避免挤压聊天页等占满全屏的页面；层级高于聊天窗口（z-[9999]） -->
    <Teleport to="body">
        <div v-if="visible" class="fixed top-20 left-1/2 -translate-x-1/2 z-[10000] w-[min(56rem,calc(100%-2rem))]">
            <div role="alert" class="alert alert-warning shadow-2xl">
                <KeyRound class="w-6 h-6 shrink-0" />
                <span class="text-sm">{{ message }}</span>
                <div class="flex gap-2">
                    <router-link :to="{ name: 'profile', hash: '#gemini-key' }" class="btn btn-sm">
                        {{ geminiKey.problemCode === 'gemini_quota_exceeded' ? 'Usage & limits'
                            : geminiKey.hasKey ? 'Update key' : 'Set up key' }}
                    </router-link>
                    <button class="btn btn-sm btn-ghost" aria-label="Dismiss" @click="dismiss">
                        <X class="w-4 h-4" />
                    </button>
                </div>
            </div>
        </div>
    </Teleport>
</template>
