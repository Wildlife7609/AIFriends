<script setup>
import { ref, computed, watch } from 'vue'
import { Ban, Check, ImageIcon, RotateCcw, Sparkles, Trash2, Upload } from '@lucide/vue'
import api from '@/js/http/api.js'
import { getApiErrorMessage } from '@/js/http/apiError.js'
import { useBackgroundStore } from '@/stores/background'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import { PRESETS, STYLES, QUALITIES, VEIL_MIN, VEIL_MAX, READABLE_VEIL, DESCRIPTION_MAX } from '@/js/backgrounds.js'

const open = defineModel('open', { type: Boolean, default: false })

const background = useBackgroundStore()
const user = useUserStore()
const toast = useToastStore()

const errorMessage = (err, fallback) => getApiErrorMessage(err, fallback)

const choices = computed(() => [
    ...PRESETS.map(p => ({ id: p.id, label: p.label, thumb: p.thumb })),
    { id: 'none', label: 'None' },
    ...(user.isLogin() && background.image ? [{ id: 'custom', label: 'My Picture', thumb: background.image }] : []),
])

async function choose(id) {
    if (id === background.preset) return
    try {
        await background.update({ preset: id })
    } catch (err) {
        toast.show(errorMessage(err, "Couldn't change the background. Please try again."), 'error', 4000)
    }
}

// Dragging shows the new veil right away; it is saved when the slider is let go
function previewVeil(event) {
    background.veil = Number(event.target.value)
}

async function saveVeil(value) {
    try {
        await background.update({ veil: value })
    } catch (err) {
        toast.show(errorMessage(err, "Couldn't save the veil. Please try again."), 'error', 4000)
    }
}

// --- Your own picture ---

const fileInput = ref(null)
const uploading = ref(false)

async function uploadFile(file) {
    uploading.value = true
    try {
        await background.upload(file)
        toast.show('Background updated.')
        return true
    } catch (err) {
        toast.show(errorMessage(err, "Couldn't upload the picture. Please try again."), 'error', 4000)
        return false
    } finally {
        uploading.value = false
    }
}

async function onFileChosen(event) {
    const file = event.target.files?.[0]
    event.target.value = ''  // choosing the same file again still fires change
    if (file) await uploadFile(file)
}

async function removeImage() {
    try {
        await background.removeImage()
        toast.show('Your picture was removed.')
    } catch (err) {
        toast.show(errorMessage(err, "Couldn't remove the picture. Please try again."), 'error', 4000)
    }
}

const style = ref('any')
const quality = ref('fast')
const selectedQuality = computed(() => QUALITIES.find(q => q.id === quality.value))
const description = ref('')
const generating = ref(false)
const generated = ref('')
const generateError = ref('')

const selectedStyle = computed(() => STYLES.find(s => s.id === style.value))
const descriptionPlaceholder = computed(() => selectedStyle.value.emptyScene
    ? `Describe a scene (optional). Left empty: ${selectedStyle.value.emptyScene}`
    : 'Describe the scene, e.g. a rainy street in Kyoto')
// 'Any style' has nothing to draw without a description
const canGenerate = computed(() => !generating.value && (style.value !== 'any' || description.value.trim() !== ''))

function resetGenerator() {
    style.value = 'any'
    quality.value = 'fast'
    description.value = ''
    generated.value = ''
    generateError.value = ''
}

// Another account on this device must not see the last one's preview, words or errors
watch(() => user.id, resetGenerator)

async function generate() {
    generating.value = true
    generateError.value = ''
    try {
        const res = await api.post('/api/user/background/generate/', {
            style: style.value,
            description: description.value.trim(),
            quality: quality.value,
        })
        generated.value = res.data.image_base64
    } catch (err) {
        generateError.value = errorMessage(err, "Couldn't generate the background. Please try again.")
    } finally {
        generating.value = false
    }
}

async function useGenerated() {
    const blob = await (await fetch(generated.value)).blob()
    const type = blob.type || 'image/jpeg'
    if (await uploadFile(new File([blob], `generated.${type.split('/')[1]}`, { type }))) {
        // Done with this round: keep the chosen style and quality, start the next one with an empty box.
        // (After a plain Generate the words stay, so they can be tweaked for "Try again".)
        generated.value = ''
        description.value = ''
        generateError.value = ''
    }
}
</script>

<template>
    <!-- Teleported out of the navbar: its backdrop-blur would trap this fixed dialog inside the navbar's box.
         A light backdrop so the background can be judged while changing it. -->
    <Teleport to="body">
    <dialog class="modal modal-bottom sm:modal-middle bg-base-content/10" :class="{ 'modal-open': open }">
        <div class="modal-box sm:max-w-2xl p-5 sm:p-6 flex flex-col max-h-[88vh] shadow-2xl border border-base-300">
            <h3 class="font-extrabold text-xl mb-4 flex items-center gap-2">
                <ImageIcon class="w-6 h-6 text-primary" />
                Background
            </h3>

            <div class="flex-1 overflow-y-auto min-h-0 space-y-6 pr-1">
                <!-- Pictures -->
                <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    <button v-for="choice in choices" :key="choice.id" type="button" @click="choose(choice.id)"
                        class="rounded-box overflow-hidden border-2 text-left transition-colors bg-base-100"
                        :class="background.preset === choice.id ? 'border-primary' : 'border-base-300 hover:border-base-content/30'">
                        <div class="aspect-video relative bg-base-200">
                            <img v-if="choice.thumb" :src="choice.thumb" alt="" class="w-full h-full object-cover">
                            <div v-else class="w-full h-full flex items-center justify-center text-base-content/40">
                                <Ban class="w-6 h-6" />
                            </div>
                            <span v-if="background.preset === choice.id"
                                class="absolute top-2 right-2 badge badge-primary badge-sm px-1">
                                <Check class="w-3 h-3" />
                            </span>
                        </div>
                        <div class="px-3 py-2 text-sm font-semibold truncate">{{ choice.label }}</div>
                    </button>
                </div>

                <!-- Veil -->
                <div v-if="background.current" class="space-y-2">
                    <div class="flex items-center justify-between">
                        <span class="font-bold text-sm">Veil</span>
                        <div class="flex items-center gap-2">
                            <span class="text-sm tabular-nums text-base-content/70">{{ background.current.veil }}%</span>
                            <button v-if="background.veil !== null" type="button" class="btn btn-ghost btn-xs"
                                @click="saveVeil(null)" title="Back to this picture's default veil">
                                <RotateCcw class="w-4 h-4" /> Default
                            </button>
                        </div>
                    </div>
                    <input type="range" class="range range-primary range-sm w-full" :min="VEIL_MIN" :max="VEIL_MAX"
                        step="5" :value="background.current.veil" @input="previewVeil"
                        @change="saveVeil(Number($event.target.value))" aria-label="Veil">
                    <p v-if="background.current.veil < READABLE_VEIL" class="text-xs text-warning font-medium">
                        Below {{ READABLE_VEIL }}% some text may be hard to read.
                    </p>
                    <p v-else class="text-xs text-base-content/60">
                        A thicker veil keeps text easy to read; a thinner one shows more of the picture.
                    </p>
                </div>

                <!-- Your own picture -->
                <div v-if="user.isLogin()" class="border-t border-base-300 pt-5 space-y-4">
                    <div class="font-bold text-sm">Your own picture</div>
                    <div class="flex flex-wrap items-center gap-2">
                        <button type="button" class="btn btn-sm btn-outline" :disabled="uploading"
                            @click="fileInput.click()">
                            <span v-if="uploading" class="loading loading-spinner loading-xs"></span>
                            <Upload v-else class="w-4 h-4" />
                            Upload a picture
                        </button>
                        <button v-if="background.image" type="button" class="btn btn-sm btn-ghost text-error"
                            @click="removeImage">
                            <Trash2 class="w-4 h-4" /> Remove my picture
                        </button>
                        <span class="text-xs text-base-content/50">JPEG, PNG, WebP or GIF, up to 10 MB</span>
                    </div>
                    <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" class="hidden"
                        @change="onFileChosen">

                    <div class="rounded-box bg-base-200/60 p-4 space-y-3">
                        <div class="font-semibold text-sm flex items-center gap-1.5">
                            <Sparkles class="w-4 h-4 text-primary" /> Generate with AI
                        </div>
                        <div class="flex flex-wrap gap-2">
                            <button v-for="s in STYLES" :key="s.id" type="button" class="btn btn-xs"
                                :class="style === s.id ? 'btn-primary' : 'btn-outline'" @click="style = s.id">
                                {{ s.label }}
                            </button>
                        </div>
                        <p class="text-xs text-base-content/60">{{ selectedStyle.hint }}</p>
                        <input v-model="description" :maxlength="DESCRIPTION_MAX"
                            class="input input-bordered input-sm w-full" :placeholder="descriptionPlaceholder"
                            @keyup.enter="canGenerate && generate()">
                        <div class="flex flex-wrap items-center gap-3">
                            <div class="join" role="group" aria-label="Quality">
                                <button v-for="q in QUALITIES" :key="q.id" type="button" class="btn btn-sm join-item"
                                    :class="quality === q.id ? 'btn-primary' : 'btn-outline'" @click="quality = q.id">
                                    {{ q.label }}
                                </button>
                            </div>
                            <button type="button" class="btn btn-primary btn-sm" :disabled="!canGenerate"
                                @click="generate">
                                <span v-if="generating" class="loading loading-spinner loading-xs"></span>
                                {{ generated ? 'Try again' : 'Generate' }}
                            </button>
                        </div>
                        <p class="text-xs text-base-content/60">
                            {{ selectedQuality.hint }} Uses your own Gemini key.
                        </p>
                        <p v-if="generateError" class="text-xs text-error">{{ generateError }}</p>
                        <div v-if="generated" class="space-y-2">
                            <img :src="generated" alt="Generated background" class="w-full rounded-box aspect-video object-cover">
                            <button type="button" class="btn btn-primary btn-sm" :disabled="uploading"
                                @click="useGenerated">
                                <span v-if="uploading" class="loading loading-spinner loading-xs"></span>
                                Use as background
                            </button>
                        </div>
                    </div>
                </div>
                <p v-else class="border-t border-base-300 pt-5 text-sm text-base-content/70">
                    <RouterLink :to="{ name: 'login' }" class="link link-primary" @click="open = false">Log in</RouterLink>
                    to upload a picture or generate one with AI.
                </p>
            </div>

            <div class="modal-action border-t border-base-200 pt-4 mt-4 shrink-0">
                <button type="button" class="btn px-6" @click="open = false">Done</button>
            </div>
        </div>
        <form method="dialog" class="modal-backdrop">
            <button type="button" @click="open = false">close</button>
        </form>
    </dialog>
    </Teleport>
</template>
