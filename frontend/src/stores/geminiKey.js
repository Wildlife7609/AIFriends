import { defineStore } from "pinia"
import { ref } from "vue"

// 用户自己的 Gemini API Key 状态（只保存是否已设置和末 4 位，不保存 Key 本身）
export const useGeminiKeyStore = defineStore('geminiKey', () => {
    const hasKey = ref(null)      // null = 尚未查询
    const keyHint = ref('')
    const updateTime = ref(null)
    const problem = ref('')       // 最近一次 AI 功能因 Key 出错时的提示
    const photoUnavailable = ref(false)  // 当前 Key 无法生成照片（免费版不提供），禁用 📷
    const searchUnavailable = ref(false) // 当前 Key 无法联网搜索（免费版不提供或额度用完），禁用 🌐

    function setStatus(data) {
        hasKey.value = !!data.has_key
        keyHint.value = data.key_hint || ''
        updateTime.value = data.update_time || null
        if (hasKey.value) problem.value = ''
        photoUnavailable.value = false  // 换了 Key 后重新允许尝试
        searchUnavailable.value = false
    }

    function reportProblem(code, msg) {
        if (code === 'gemini_key_missing') hasKey.value = false
        if (code === 'gemini_paid_required') photoUnavailable.value = true
        problem.value = msg || ''
    }

    // 联网失败只在本次打开网站期间记住：Google 分不清"免费版不支持"和"额度暂时用完"
    function reportSearchUnavailable() {
        searchUnavailable.value = true
    }

    function clearProblem() {
        problem.value = ''
    }

    function reset() {
        hasKey.value = null
        keyHint.value = ''
        updateTime.value = null
        problem.value = ''
        photoUnavailable.value = false
        searchUnavailable.value = false
    }

    return { hasKey, keyHint, updateTime, problem, photoUnavailable, searchUnavailable, setStatus, reportProblem, reportSearchUnavailable, clearProblem, reset }
})

export function isGeminiKeyError(code) {
    return typeof code === 'string' && code.startsWith('gemini_')
}
