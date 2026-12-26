<script setup>
import { nextTick, onBeforeUnmount, useId, useTemplateRef } from 'vue'
import Croppie from 'croppie'
import 'croppie/croppie.css'

const props = defineProps({
    title: { type: String, default: 'Adjust Photo' },
    subtitle: { type: String, default: 'Drag and zoom to frame your image' },
    viewportType: { type: String, default: 'circle' },
    viewportWidth: { type: Number, default: 250 },
    viewportHeight: { type: Number, default: 250 },
    boundaryWidth: { type: Number, default: 300 },
    boundaryHeight: { type: Number, default: 300 },
    scaleFactor: { type: Number, default: 4 },
})

const emit = defineEmits(['crop', 'invalid'])

const titleId = useId()
const dialog = useTemplateRef('dialog')
const croppieElement = useTemplateRef('croppieElement')
let croppieInstance = null
let initFrameId = null
let modalSessionId = 0

// 浏览器读不出的文件（如改了扩展名的 .txt）不能交给 Croppie：它不报错，裁出来是一张空白 PNG，
// 后端看到的是合法图片，会照常保存
const canLoadImage = (url) => new Promise(resolve => {
    const img = new Image()
    img.onload = () => resolve(true)
    img.onerror = () => resolve(false)
    img.src = url
})

const cancelPendingInit = () => {
    modalSessionId++
    if (initFrameId !== null) {
        cancelAnimationFrame(initFrameId)
        initFrameId = null
    }
}

const cleanupCroppie = () => {
    if (croppieInstance) {
        croppieInstance.destroy()
        croppieInstance = null
    }
}

const showModal = async (url) => {
    cancelPendingInit()
    const sessionId = modalSessionId

    if (!await canLoadImage(url)) {
        if (sessionId === modalSessionId) emit('invalid')
        return
    }
    if (sessionId !== modalSessionId || !dialog.value) return

    if (!dialog.value.open) {
        dialog.value.showModal()
    }
    await nextTick()
    if (sessionId !== modalSessionId || !dialog.value?.open) return

    initFrameId = requestAnimationFrame(() => {
        initFrameId = null
        if (sessionId !== modalSessionId || !dialog.value?.open || !croppieElement.value) return
        if (!croppieInstance) {
            croppieInstance = new Croppie(croppieElement.value, {
                viewport: { width: props.viewportWidth, height: props.viewportHeight, type: props.viewportType },
                boundary: { width: props.boundaryWidth, height: props.boundaryHeight },
                showZoomer: true,
                enableOrientation: true
            })
        }
        croppieInstance.bind({ url })
    })
}

const handleDialogClose = () => {
    if (dialog.value?.open) return
    cancelPendingInit()
    cleanupCroppie()
    if (dialog.value) {
        dialog.value.returnValue = ''
    }
}

const closeModal = () => {
    cancelPendingInit()
    if (dialog.value?.open) {
        dialog.value.close()
    } else {
        cleanupCroppie()
    }
}

onBeforeUnmount(() => {
    cancelPendingInit()
    cleanupCroppie()
})

const handleCrop = async () => {
    if (!croppieInstance) return
    const sessionId = modalSessionId

    const result = await croppieInstance.result({
        type: 'base64',
        size: {
            width: props.viewportWidth * props.scaleFactor,
            height: props.viewportHeight * props.scaleFactor
        },
        format: 'png',
        circle: props.viewportType === 'circle'
    })

    if (sessionId !== modalSessionId) return
    emit('crop', result)
    closeModal()
}

defineExpose({ showModal, closeModal })
</script>

<template>
    <dialog ref="dialog" :aria-labelledby="titleId" class="modal modal-bottom sm:modal-middle backdrop-blur-sm transition-all duration-300"
        @close="handleDialogClose">
        <div
            class="modal-box transition-none flex flex-col items-center max-w-md bg-base-100 shadow-2xl border border-base-200">
            <!-- Header -->
            <div class="w-full pb-4 mb-2 border-b border-base-200">
                <h3 :id="titleId"
                    class="font-extrabold text-2xl bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                    {{ title }}
                </h3>
                <p class="text-sm text-base-content/60 mt-1">{{ subtitle }}</p>
            </div>

            <!-- Cropper Container -->
            <div
                class="w-full flex justify-center py-6 bg-gradient-to-b from-base-200/50 to-base-200/20 rounded-box ring-1 ring-base-content/5 mt-4">
                <div ref="croppieElement"></div>
            </div>

            <!-- Actions -->
            <div class="modal-action w-full flex justify-end gap-3 mt-8">
                <button type="button" class="btn btn-ghost"
                    @click="closeModal">
                    Cancel
                </button>
                <button type="button"
                    class="btn btn-primary px-8"
                    @click="handleCrop">
                    Apply Changes
                </button>
            </div>
        </div>
        <form method="dialog" class="modal-backdrop bg-base-300/40">
            <button>close</button>
        </form>
    </dialog>
</template>

<style scoped>
dialog:modal {
    overscroll-behavior: contain;
}

dialog::backdrop {
    overflow: hidden;
    overscroll-behavior: contain;
}

:deep(.croppie-container) {
    width: 100%;
    max-height: 440px;
    padding-bottom: 1rem;
}

:deep(.cr-boundary) {
    border-radius: 1rem;
    box-shadow: inset 0 0 20px rgba(0, 0, 0, 0.05);
}

/* Slider Wrapper */
:deep(.cr-slider-wrap) {
    display: flex !important;
    align-items: center;
    justify-content: center;
    gap: 1rem;
    width: 80%;
    max-width: 300px;
    margin: 1.5rem auto 0 !important;
}

/* Zoom out icon */
:deep(.cr-slider-wrap::before) {
    content: "−";
    font-size: 1.5rem;
    font-weight: 400;
    color: var(--fallback-bc, oklch(var(--bc) / 0.4));
    line-height: 1;
}

/* Zoom in icon */
:deep(.cr-slider-wrap::after) {
    content: "+";
    font-size: 1.5rem;
    font-weight: 400;
    color: var(--fallback-bc, oklch(var(--bc) / 0.4));
    line-height: 1;
}

/* Track */
:deep(.cr-slider) {
    -webkit-appearance: auto !important;
    appearance: auto !important;
    flex-grow: 1;
    margin: 0 !important;
    cursor: pointer;
    /* This modern CSS property naturally colors the left filled part of the track and thumb */
    accent-color: var(--fallback-p, oklch(var(--p) / 1));
}
</style>
