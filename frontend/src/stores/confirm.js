import { defineStore } from "pinia"
import { ref } from "vue"

// 全局确认框：代替浏览器自带的 confirm()，样式和网站一致，手机上也正常显示。
// 用法：if (!await useConfirmStore().ask({ title, message, confirmText })) return
export const useConfirmStore = defineStore('confirm', () => {
    const visible = ref(false)
    const title = ref('')
    const message = ref('')
    const confirmText = ref('Confirm')
    const danger = ref(true)
    let resolver = null

    function ask(options) {
        title.value = options.title || 'Are you sure?'
        message.value = options.message || ''
        confirmText.value = options.confirmText || 'Confirm'
        danger.value = options.danger !== false
        visible.value = true
        return new Promise(resolve => { resolver = resolve })
    }

    function answer(ok) {
        visible.value = false
        resolver?.(ok)
        resolver = null
    }

    return { visible, title, message, confirmText, danger, ask, answer }
})
