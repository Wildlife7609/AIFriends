import { defineStore } from "pinia"
import { ref } from "vue"

// 用户自己的 Gemini API Key 状态（只保存是否已设置和末 4 位，不保存 Key 本身）
export const useGeminiKeyStore = defineStore('geminiKey', () => {
    const hasKey = ref(null)      // null = 尚未查询
    const keyHint = ref('')
    const updateTime = ref(null)
    const problem = ref('')       // 最近一次 AI 功能因 Key 出错时的提示（显示在顶部黄色提示条）
    const problemCode = ref('')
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
        // 免费版不包含照片 / 联网：Key 本身没问题，换 Key 也解决不了，
        // 只在对应按钮上变暗并说明原因，不显示顶部的"更新 Key"提示条。
        // 只在本次打开网站期间记住：开通结算后刷新页面就能重试
        if (code === 'gemini_paid_required') {
            photoUnavailable.value = true
            return false
        }
        if (code === 'gemini_search_unavailable') {
            searchUnavailable.value = true
            return false
        }
        // 其余是 Key 本身的问题（没有、无效、没有权限、额度用完），所有 AI 功能都受影响
        if (code === 'gemini_key_missing') hasKey.value = false
        problem.value = msg || ''
        problemCode.value = code || ''
        return true
    }

    function clearProblem() {
        problem.value = ''
        problemCode.value = ''
    }

    function reset() {
        hasKey.value = null
        keyHint.value = ''
        updateTime.value = null
        problem.value = ''
        problemCode.value = ''
        photoUnavailable.value = false
        searchUnavailable.value = false
    }

    return { hasKey, keyHint, updateTime, problem, problemCode, photoUnavailable, searchUnavailable, setStatus, reportProblem, clearProblem, reset }
})

export function isGeminiKeyError(code) {
    return typeof code === 'string' && code.startsWith('gemini_')
}
