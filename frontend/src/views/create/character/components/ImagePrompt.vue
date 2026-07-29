<script setup>
import { ref, watch } from 'vue'
import api from '@/js/http/api.js'

const modelValue = defineModel()
const emit = defineEmits(['useAsAvatar', 'useAsBackground'])

const props = defineProps({
    initialPreviewUrl: {
        type: String,
        default: null
    }
})

const isPreviewing = ref(false)
const previewImageUrl = ref(props.initialPreviewUrl)
const previewError = ref('')
const isModalOpen = ref(false)

watch(() => props.initialPreviewUrl, (newVal) => {
    if (newVal) {
        previewImageUrl.value = newVal
    }
})

const downloadImage = () => {
    if (!previewImageUrl.value) return
    const link = document.createElement('a')
    link.href = previewImageUrl.value
    link.download = 'character_preview.png'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
}

const previewFile = ref(null)

const handlePreview = async () => {
    if (!modelValue.value || !modelValue.value.trim()) {
        previewError.value = 'Please input an image prompt first.'
        return
    }

    try {
        isPreviewing.value = true
        previewError.value = ''
        previewImageUrl.value = null
        previewFile.value = null

        const res = await api.post('/api/create/character/preview_image/', {
            image_prompt: modelValue.value.trim()
        })

        const data = res.data
        if (data.result === true && data.image_base64) {
            previewImageUrl.value = data.image_base64
            // Convert to a File object
            fetch(data.image_base64)
                .then(res => res.blob())
                .then(blob => {
                    previewFile.value = new File([blob], 'preview_portrait.png', { type: 'image/png' })
                })
        } else {
            previewError.value = data.msg || 'Failed to generate preview image.'
        }
    } catch (err) {
        previewError.value = err.response?.data?.msg || err.message || 'An error occurred during preview generation.'
    } finally {
        isPreviewing.value = false
    }
}

defineExpose({
    getPreviewFile: () => previewFile.value
})
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2">
            <span class="label-text font-bold text-base-content/85 flex items-center gap-1.5">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-4.5 w-4.5 text-secondary" viewBox="0 0 20 20" fill="currentColor">
                    <path fill-rule="evenodd" d="M4 5a2 2 0 00-2 2v8a2 2 0 002 2h12a2 2 0 002-2V7a2 2 0 00-2-2H4zm1.5 10a1.5 1.5 0 100-3 1.5 1.5 0 000 3zm11-1a1 1 0 11-2 0 1 1 0 012 0zM17 11H3V7h14v4z" clip-rule="evenodd" />
                </svg>
                Image Prompt Settings (生图描述设定)
            </span>
            <span class="label-text-alt text-base-content/50">Optional</span>
        </label>

        <div class="flex flex-col md:flex-row gap-5 items-stretch">
            <!-- Textarea Column -->
            <div class="flex-1 flex flex-col gap-3">
                <textarea 
                    v-model="modelValue" 
                    class="textarea textarea-bordered w-full h-36 rounded-2xl focus:textarea-primary transition-all duration-200 resize-y text-sm leading-relaxed" 
                    placeholder="Describe the stable visual features of the character (e.g., 'A 20-year-old girl named Alice, shoulder-length straight chestnut hair, bright hazel eyes, wearing a simple white t-shirt, realistic camera photo, natural lighting...'). Do not include changing actions or background details here."></textarea>
                
                <div class="flex items-center gap-3">
                    <button 
                        type="button" 
                        @click="handlePreview" 
                        :disabled="isPreviewing || !modelValue" 
                        class="btn btn-secondary btn-sm rounded-xl px-5 shadow-md shadow-secondary/15 hover:scale-[1.02] active:scale-95 transition-all duration-200">
                        <span v-if="isPreviewing" class="loading loading-spinner loading-xs mr-1"></span>
                        预览角色形象 (Preview Portrait)
                    </button>
                    <span v-if="previewError" class="text-xs text-error font-medium flex items-center gap-1">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                        </svg>
                        {{ previewError }}
                    </span>
                </div>
            </div>

            <!-- Preview Display Column -->
            <div class="w-full md:w-56 flex flex-col items-center justify-center border border-dashed border-base-300 rounded-2xl bg-base-200/30 overflow-hidden relative min-h-[176px] md:min-h-0 select-none shadow-inner">
                <!-- Interactive Hover to Zoom Container -->
                <div v-if="previewImageUrl" class="relative w-full h-full group cursor-zoom-in" @click="isModalOpen = true">
                    <img 
                        :src="previewImageUrl" 
                        class="w-full h-full object-cover transition-transform duration-300 group-hover:scale-105" 
                        alt="Character Portrait Preview" />
                    <!-- Hover Zoom Icon Overlay -->
                    <div class="absolute inset-0 bg-black/25 opacity-0 group-hover:opacity-100 flex flex-col items-center justify-center gap-1.5 transition-opacity duration-250">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-6 w-6 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0zM10 7v6m3-3H7" />
                        </svg>
                        <span class="text-white text-[11px] font-medium tracking-wide">点击放大 (Click to zoom)</span>
                    </div>
                </div>
                
                <div v-else-if="isPreviewing" class="flex flex-col items-center gap-2 text-base-content/40 p-4">
                    <span class="loading loading-spinner loading-md text-secondary animate-bounce"></span>
                    <span class="text-[11px] font-semibold tracking-wider uppercase text-secondary/70">Generating...</span>
                </div>

                <div v-else class="flex flex-col items-center text-center gap-2 p-6 text-base-content/35">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-8 w-8 opacity-60 text-secondary" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
                    </svg>
                    <span class="text-[11px] leading-normal">Portrait Preview Area</span>
                </div>
            </div>
        </div>
    </div>

    <!-- Zoom Lightbox Modal (DaisyUI structure) -->
    <dialog id="zoom_preview_modal" class="modal" :class="{ 'modal-open': isModalOpen }">
        <div class="modal-box p-0 max-w-xl bg-base-100 rounded-3xl overflow-hidden relative flex flex-col items-center border border-base-200 shadow-2xl">
            <button @click="isModalOpen = false" class="btn btn-sm btn-circle absolute right-4 top-4 text-white bg-black/40 border-none hover:bg-black/60 hover:scale-105 active:scale-95 z-20">✕</button>
            <img :src="previewImageUrl" class="max-w-full max-h-[70vh] object-contain" alt="Character Portrait Full View" />
            
            <div class="w-full p-4 bg-base-100 border-t border-base-200 flex flex-wrap gap-2 justify-center items-center">
                <button type="button" @click="downloadImage" class="btn btn-outline btn-primary btn-sm rounded-xl px-4 gap-1.5">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                    </svg>
                    下载图片
                </button>
                <button type="button" @click="emit('useAsAvatar', previewImageUrl); isModalOpen = false" class="btn btn-primary btn-sm rounded-xl px-4 gap-1.5">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
                        <path fill-rule="evenodd" d="M10 9a3 3 0 100-6 3 3 0 000 6zm-7 9a7 7 0 1114 0H3z" clip-rule="evenodd" />
                    </svg>
                    设为头像
                </button>
                <button type="button" @click="emit('useAsBackground', previewImageUrl); isModalOpen = false" class="btn btn-secondary btn-sm rounded-xl px-4 gap-1.5">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
                        <path fill-rule="evenodd" d="M4 3a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2H4zm12 12H4l4-8 3 6 2-4 3 6z" clip-rule="evenodd" />
                    </svg>
                    设为背景
                </button>
            </div>
        </div>
        <form method="dialog" class="modal-backdrop bg-black/75 backdrop-blur-xs">
            <button @click="isModalOpen = false">close</button>
        </form>
    </dialog>
</template>

<style scoped></style>

