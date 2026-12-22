<script setup>
import { ref, watch, useTemplateRef } from 'vue'
import Modal from '@/components/photo/Modal.vue'
import { Camera } from '@lucide/vue'

const props = defineProps({
    image: { type: String, default: null },
    error: { type: String, default: '' },
})

const emit = defineEmits(['updateBackgroundFile'])

const fileInputRef = useTemplateRef('fileInputRef')
const cropModal = useTemplateRef('cropModal')
const previewUrl = ref(props.image)
const selectedFile = ref(null)
const localError = ref('')

watch(() => props.image, (newImage) => {
    previewUrl.value = newImage
})

const handleFileChange = (event) => {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    localError.value = ''
    const reader = new FileReader()
    reader.onload = (e) => {
        cropModal.value?.showModal(e.target.result)
    }
    reader.readAsDataURL(file)
}

const onCrop = (croppedBase64) => {
    localError.value = ''
    previewUrl.value = croppedBase64
    fetch(croppedBase64)
        .then(res => res.blob())
        .then(blob => {
            const file = new File([blob], 'background.png', { type: 'image/png' })
            selectedFile.value = file
            emit('updateBackgroundFile', file)
        })
}

const onInvalid = () => {
    localError.value = 'Background image must be a JPEG, PNG, WebP or GIF image.'
}

const triggerFileInput = () => {
    fileInputRef.value?.click()
}

defineExpose({
    getUploadFile: () => selectedFile.value,
    setBackgroundFromBase64: (base64) => cropModal.value?.showModal(base64)
})
</script>

<template>
    <div class="form-control w-full lg:h-full lg:flex lg:flex-col"
        :data-error-field="(error || localError) ? 'true' : null">
        <div @click="triggerFileInput"
            class="relative w-full max-w-[272px] mx-auto bg-base-200 rounded-box overflow-hidden cursor-pointer border-2 border-dashed transition-colors flex flex-col items-center justify-center group aspect-[9/16] lg:aspect-auto lg:h-full lg:flex-1 lg:w-full"
            :class="(error || localError) ? 'border-error hover:border-error' : 'border-base-300 hover:border-primary'">
            <!-- Hidden file input -->
            <input type="file" ref="fileInputRef" class="hidden" accept="image/*" @change="handleFileChange" />

            <!-- Preview Image & Hover Overlay -->
            <template v-if="previewUrl">
                <img :src="previewUrl" class="absolute inset-0 w-full h-full object-cover" />
                <div
                    class="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                    <span class="text-white font-semibold flex items-center gap-2">
                        <Camera class="h-6 w-6 mb-1" />
                        Change Background
                    </span>
                </div>
            </template>

            <!-- Upload Placeholder (if no image) -->
            <div v-else
                class="flex flex-col items-center gap-3 text-base-content/50 group-hover:text-primary transition-colors p-4">
                <Camera class="h-8 w-8 mb-2" />
                <span class="font-semibold text-center text-sm">Upload Background</span>
                <span class="text-xs opacity-75">General Size (9:16)</span>
            </div>
        </div>

        <p v-if="localError || error" role="alert" class="text-xs text-error text-center mt-2">
            {{ localError || error }}
        </p>

        <Modal ref="cropModal" :viewportWidth="180" :viewportHeight="320" viewportType="square" :boundaryWidth="260"
            :boundaryHeight="400" :scaleFactor="6" title="Adjust Background"
            subtitle="Drag and zoom to frame your background image" @crop="onCrop" @invalid="onInvalid" />
    </div>
</template>

<style scoped></style>