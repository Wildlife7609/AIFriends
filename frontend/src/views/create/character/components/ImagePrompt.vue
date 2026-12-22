<script setup>
import { Download, ImageIcon, TriangleAlert, UserRound, X, ZoomIn } from '@lucide/vue'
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
            const blob = await (await fetch(data.image_base64)).blob()
            previewFile.value = new File([blob], 'preview_portrait.png', { type: 'image/png' })
        } else {
            previewError.value = data.msg || 'Failed to generate preview image.'
        }
    } catch (err) {
        if (!err?.handledByBanner) {
            previewError.value = err?.isApiError ? err.message : 'Failed to generate preview image.'
        }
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
                <ImageIcon class="h-4 w-4 text-secondary" />
                Image Prompt Settings
            </span>
            <span class="label-text-alt text-base-content/50">Optional</span>
        </label>

        <div class="flex flex-col md:flex-row gap-5 items-stretch">
            <!-- Textarea Column -->
            <div class="flex-1 flex flex-col gap-3">
                <textarea v-model="modelValue"
                    class="textarea textarea-bordered w-full h-36 focus:textarea-primary transition-all duration-200 resize-y text-sm leading-relaxed"
                    placeholder="Describe the stable visual features of the character (e.g., 'A 20-year-old girl named Alice, shoulder-length straight chestnut hair, bright hazel eyes, wearing a simple white t-shirt, realistic camera photo, natural lighting...'). Do not include changing actions or background details here."></textarea>

                <div class="flex items-center gap-3">
                    <button type="button" @click="handlePreview" :disabled="isPreviewing || !modelValue"
                        class="btn btn-secondary btn-sm px-5">
                        <span v-if="isPreviewing" class="loading loading-spinner loading-xs mr-1"></span>
                        Preview Portrait
                    </button>
                    <span v-if="previewError" class="text-xs text-error font-medium flex items-center gap-1">
                        <TriangleAlert class="h-4 w-4" />
                        {{ previewError }}
                    </span>
                </div>
                <p class="text-xs text-base-content/60 leading-relaxed">
                    Photos in chat are drawn from this description once you save. Previewing is optional.
                    Leave it empty and the person in each photo will look different.
                </p>
            </div>

            <!-- Preview Display Column -->
            <div
                class="w-full md:w-56 flex flex-col items-center justify-center border border-dashed border-base-300 rounded-box bg-base-200/30 overflow-hidden relative min-h-[176px] md:min-h-0 select-none">
                <!-- Interactive Hover to Zoom Container -->
                <div v-if="previewImageUrl" class="relative w-full h-full group cursor-zoom-in"
                    @click="isModalOpen = true">
                    <img :src="previewImageUrl"
                        class="w-full h-full object-cover transition-transform duration-300 group-hover:scale-105"
                        alt="Character Portrait Preview" />
                    <!-- Hover Zoom Icon Overlay -->
                    <div
                        class="absolute inset-0 bg-black/25 opacity-0 group-hover:opacity-100 flex flex-col items-center justify-center gap-1.5 transition-opacity duration-250">
                        <ZoomIn class="h-6 w-6 text-white" />
                        <span class="text-white text-[11px] font-medium tracking-wide">Click to zoom</span>
                    </div>
                </div>

                <div v-else-if="isPreviewing" class="flex flex-col items-center gap-2 text-base-content/40 p-4">
                    <span class="loading loading-spinner loading-md text-secondary animate-bounce"></span>
                    <span
                        class="text-[11px] font-semibold tracking-wider uppercase text-secondary/70">Generating...</span>
                </div>

                <div v-else class="flex flex-col items-center text-center gap-2 p-6 text-base-content/35">
                    <ImageIcon class="h-8 w-8 opacity-60 text-secondary" />
                    <span class="text-[11px] leading-normal">Portrait Preview Area</span>
                </div>
            </div>
        </div>
    </div>

    <!-- Zoom Lightbox Modal (DaisyUI structure) -->
    <dialog id="zoom_preview_modal" class="modal" :class="{ 'modal-open': isModalOpen }">
        <div
            class="modal-box p-0 max-w-xl bg-base-100 rounded-box overflow-hidden relative flex flex-col items-center border border-base-200 shadow-2xl">
            <button @click="isModalOpen = false"
                class="btn btn-sm btn-circle absolute right-4 top-4 text-white bg-black/40 border-none hover:bg-black/60 z-20"
                aria-label="Close">
                <X class="w-4 h-4" />
            </button>
            <img :src="previewImageUrl" class="max-w-full max-h-[70vh] object-contain"
                alt="Character Portrait Full View" />

            <div
                class="w-full p-4 bg-base-100 border-t border-base-200 flex flex-wrap gap-2 justify-center items-center">
                <button type="button" @click="downloadImage" class="btn btn-outline btn-primary btn-sm px-4 gap-1.5">
                    <Download class="h-4 w-4" />
                    Download
                </button>
                <button type="button" @click="emit('useAsAvatar', previewImageUrl); isModalOpen = false"
                    class="btn btn-primary btn-sm px-4 gap-1.5">
                    <UserRound class="h-4 w-4" />
                    Set as Avatar
                </button>
                <button type="button" @click="emit('useAsBackground', previewImageUrl); isModalOpen = false"
                    class="btn btn-secondary btn-sm px-4 gap-1.5">
                    <ImageIcon class="h-4 w-4" />
                    Set as Background
                </button>
            </div>
        </div>
        <form method="dialog" class="modal-backdrop bg-black/75 backdrop-blur-xs">
            <button @click="isModalOpen = false">close</button>
        </form>
    </dialog>
</template>

<style scoped></style>
