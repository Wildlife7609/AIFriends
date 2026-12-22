<script setup>
import { ref, watch, useTemplateRef } from 'vue'
import { Camera } from '@lucide/vue'
import Modal from './Modal.vue'

const props = defineProps({
    photo: { type: String, default: null },
    label: { type: String, default: 'Photo' },
    error: { type: String, default: '' },
})
const emit = defineEmits(['updatePhotoFile'])

const myPhoto = ref(props.photo)
const fileInput = useTemplateRef('fileInput')
const cropModal = useTemplateRef('cropModal')
const uploadFile = ref(null)
const localError = ref('')

watch(() => props.photo, newPhoto => {
    myPhoto.value = newPhoto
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
    myPhoto.value = croppedBase64
    fetch(croppedBase64)
        .then(res => res.blob())
        .then(blob => {
            const file = new File([blob], 'avatar.png', { type: 'image/png' })
            uploadFile.value = file
            emit('updatePhotoFile', file)
        })
}

const onInvalid = () => {
    localError.value = `${props.label} must be a JPEG, PNG, WebP or GIF image.`
}

const triggerFileInput = () => {
    fileInput.value?.click()
}

defineExpose({
    getUploadFile: () => uploadFile.value,
    setPhotoFromBase64: (base64) => cropModal.value?.showModal(base64)
})
</script>

<template>
    <div class="flex flex-col w-full mb-4" :data-error-field="(error || localError) ? 'true' : null">
        <!-- Centered Photo and Button -->
        <div class="flex flex-col items-center gap-6">
            <div class="relative group mt-[25px]">
                <div class="avatar">
                    <!-- Premium ring, shadow, and hover effect -->
                    <div @click="triggerFileInput"
                        class="w-36 h-36 rounded-full ring-4 ring-offset-base-100 ring-offset-4 shadow-md transition-all duration-300 cursor-pointer overflow-hidden bg-base-200 flex items-center justify-center"
                        :class="(error || localError) ? 'ring-error/60 group-hover:ring-error' : 'ring-primary/20 group-hover:ring-primary/50'">
                        <img v-if="myPhoto" :src="myPhoto" alt="Avatar" class="w-full h-full object-cover" />
                        <div v-else
                            class="flex flex-col items-center gap-1 text-base-content/50 group-hover:text-primary transition-colors mt-2">
                            <Camera class="h-8 w-8 mb-1" />
                            <span class="text-xs font-semibold text-center leading-tight">Upload</span>
                        </div>
                    </div>
                </div>
                <!-- Camera Badge -->
                <div @click="triggerFileInput"
                    class="absolute bottom-1 right-2 bg-primary rounded-full p-2 shadow-md cursor-pointer hover:bg-primary/90 transition-colors z-10 flex items-center justify-center">
                    <Camera class="w-6 h-6 text-primary-content" />
                </div>
            </div>

            <button type="button" @click="triggerFileInput"
                class="btn btn-outline btn-primary px-8">
                Upload New
            </button>
            <p v-if="localError || error" role="alert" class="text-xs text-error text-center -mt-3">
                {{ localError || error }}
            </p>
            <input ref="fileInput" type="file" class="hidden" accept="image/*" @change="handleFileChange" />

            <Modal ref="cropModal" @crop="onCrop" @invalid="onInvalid" />
        </div>
    </div>
</template>

<style scoped></style>