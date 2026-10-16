import { defineStore } from "pinia"
import { ref } from "vue"

// 用户自己的 Gemini API Key 状态（只保存是否已设置和末 4 位，不保存 Key 本身）
export const useGeminiKeyStore = defineStore('geminiKey', () => {
    const hasKey = ref(null)      // null = 尚未查询
    const keyHint = ref('')
    const updateTime = ref(null)
    const problem = ref('')       // 最近一次 AI 功能因 Key 出错时的提示

    function setStatus(data) {
        hasKey.value = !!data.has_key
        keyHint.value = data.key_hint || ''
        updateTime.value = data.update_time || null
        if (hasKey.value) problem.value = ''
    }

    function reportProblem(code, msg) {
        if (code === 'gemini_key_missing') hasKey.value = false
        problem.value = msg || ''
    }

    function clearProblem() {
        problem.value = ''
    }

    function reset() {
        hasKey.value = null
        keyHint.value = ''
        updateTime.value = null
        problem.value = ''
    }

    return { hasKey, keyHint, updateTime, problem, setStatus, reportProblem, clearProblem, reset }
})

export function isGeminiKeyError(code) {
    return typeof code === 'string' && code.startsWith('gemini_')
}
