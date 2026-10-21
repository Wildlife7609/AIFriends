import { defineStore } from "pinia"
import { ref, computed } from "vue"
import api from "@/js/http/api.js"
import { resolveBackground, DEFAULT_PRESET, PRESET_IDS } from "@/js/backgrounds.js"
import { useUserStore } from "@/stores/user"

// 背景设置：登录用户存在账号里（换设备也跟着走），同时缓存在浏览器里，打开页面时立刻显示，不会先闪一下纯色。
// 未登录时只存在浏览器里，也不能用自己的图片。
const STORAGE_KEY = 'background'
const DEFAULTS = { preset: DEFAULT_PRESET, veil: null, image: '' }

function readSaved() {
    try {
        const saved = JSON.parse(localStorage.getItem(STORAGE_KEY))
        if (saved && typeof saved === 'object') {
            // A preset that no longer exists (e.g. the old 'auto') falls back to the default picture
            return { ...DEFAULTS, ...saved, preset: PRESET_IDS.includes(saved.preset) ? saved.preset : DEFAULT_PRESET }
        }
    } catch {
        // 无痕模式或数据损坏：用默认设置
    }
    return { ...DEFAULTS }
}

export const useBackgroundStore = defineStore('background', () => {
    const saved = readSaved()
    const preset = ref(saved.preset)
    const veil = ref(saved.veil)
    const image = ref(saved.image)
    // NavBar 切换主题时同步过来；每张图的默认纱浓度看主题深浅
    const theme = ref('light')

    const settings = () => ({ preset: preset.value, veil: veil.value, image: image.value })
    const current = computed(() => resolveBackground(settings(), theme.value))

    function apply(data) {
        preset.value = data.preset
        veil.value = data.veil ?? null
        image.value = data.image || ''
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(settings()))
        } catch {
            // 存不了也不影响本次显示
        }
    }

    // 登录后从账号读取（自定义图片的地址会过期，每次打开都重新拿）
    async function load() {
        const res = await api.get('/api/user/background/')
        if (res.data?.result) apply(res.data.data)
    }

    // 先在页面上生效，登录了再存到账号；保存失败则恢复原样并把错误抛给调用方
    async function update(changes) {
        const before = settings()
        apply({ ...before, ...changes })
        if (!useUserStore().isLogin()) return
        try {
            const res = await api.post('/api/user/background/', changes)
            apply(res.data.data)
        } catch (err) {
            apply(before)
            throw err
        }
    }

    async function upload(file) {
        const form = new FormData()
        form.append('image', file)
        const res = await api.post('/api/user/background/', form)
        apply(res.data.data)
    }

    async function removeImage() {
        const res = await api.delete('/api/user/background/')
        apply(res.data.data)
    }

    // 退出登录：自己的图片属于账号，不留在这台设备上
    function forgetAccountImage() {
        if (!image.value && preset.value !== 'custom') return
        apply({ preset: preset.value === 'custom' ? DEFAULT_PRESET : preset.value, veil: veil.value, image: '' })
    }

    return { preset, veil, image, theme, current, apply, load, update, upload, removeImage, forgetAccountImage }
})
