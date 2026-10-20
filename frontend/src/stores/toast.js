import { defineStore } from "pinia"
import { ref } from "vue"

// 全局提示：显示在页面最外层，跳转页面后仍然可见（如"创建成功"后立即跳到个人空间）。type: success / warning / error
export const useToastStore = defineStore('toast', () => {
    const visible = ref(false)
    const message = ref('')
    const type = ref('success')
    let timer = null

    function show(msg, toastType = 'success', duration = 2500) {
        message.value = msg
        type.value = toastType
        visible.value = true
        clearTimeout(timer)
        timer = setTimeout(() => { visible.value = false }, duration)
    }

    return { visible, message, type, show }
})
