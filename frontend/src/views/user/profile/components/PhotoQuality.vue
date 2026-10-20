<script setup>
import { ref, onMounted } from 'vue'
import api from '@/js/http/api'

const emit = defineEmits(['toast'])

// Only the option name goes to the server; it picks the actual image model
const options = [
    { value: 'fast', label: 'Fast', time: 'about 5 seconds', desc: 'Quick snapshots for everyday chats.' },
    { value: 'hd', label: 'HD', time: 'about 10 seconds', desc: 'Cleaner detail and closer to the character, especially anime styles.' },
]

const quality = ref('fast')
const isSaving = ref(false)

onMounted(async () => {
    try {
        const res = await api.get('/api/user/photo_quality/')
        if (res.data.result) quality.value = res.data.data.photo_quality
    } catch {
        // 查询失败时保持默认显示
    }
})

async function choose(value) {
    if (value === quality.value || isSaving.value) return
    const previous = quality.value
    quality.value = value
    try {
        isSaving.value = true
        const res = await api.post('/api/user/photo_quality/', { photo_quality: value })
        if (!res.data.result) throw new Error(res.data.msg)
        emit('toast', `Photo quality set to ${options.find(o => o.value === value).label}`, true)
    } catch (err) {
        quality.value = previous
        emit('toast', err.response?.data?.msg || err.message || 'Failed to save', false)
    } finally {
        isSaving.value = false
    }
}
</script>

<template>
    <div class="flex flex-col gap-4">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label v-for="option in options" :key="option.value"
                class="flex gap-3 p-5 rounded-box border-2 cursor-pointer transition-colors"
                :class="quality === option.value ? 'border-primary bg-primary/5' : 'border-base-200 hover:border-base-300'">
                <input type="radio" name="photo-quality" class="radio radio-primary mt-1" :value="option.value"
                    :checked="quality === option.value" :disabled="isSaving" @change="choose(option.value)" />
                <span class="flex flex-col gap-1">
                    <span class="font-bold">
                        {{ option.label }}
                        <span class="font-normal text-sm text-base-content/60 ml-1">{{ option.time }}</span>
                    </span>
                    <span class="text-sm text-base-content/70">{{ option.desc }}</span>
                </span>
            </label>
        </div>
        <p class="text-sm text-base-content/60">
            Used for 📷 photos in chats and for character previews. Both cost the same on your Gemini key.
        </p>
    </div>
</template>
